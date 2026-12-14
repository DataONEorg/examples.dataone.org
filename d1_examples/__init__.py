"""

"""

import logging
import os
import urllib.parse

from flask import (
    Flask,
    request,
    Response,
    send_from_directory,
    jsonify,
    render_template,
)
from flask_headers import headers
import requests
import requests.utils
from d1_common import resource_map
from d1_examples import solr_json


APPINFO = {"name": "d1_examples", "version": "2.2.0"}

DATAONE_HOME = os.path.expanduser(os.path.join("~", ".dataone"))
CHUNK_SIZE = 1024
CERTIFICATE_FOLDER = "certificates"
CACHE_FOLDER = "cache"

ENVIRONMENTS = {
    "production": {
        "home": os.path.join(DATAONE_HOME, "env", "production"),
        "baseurl": "https://cn.dataone.org/cn",
        "login": "https://cilogon.org/?skin=dataone",
        "certificate": "client_cert.pem",
        "admin": "cnode_cert.pem",
        "cache_db": "cache.sql3",
    },
    "stage": {
        "home": os.path.join(DATAONE_HOME, "env", "stage"),
        "baseurl": "https://cn-stage.test.dataone.org/cn",
        "login": "https://cilogon.org/?skin=DataONEStage",
        "certificate": "client_cert.pem",
        "admin": "stage_cnode_cert.pem",
        "cache_db": "stage_cache.sql3",
    },
    "sandbox": {
        "home": os.path.join(DATAONE_HOME, "env", "sandbox"),
        "baseurl": "https://cn-sandbox.test.dataone.org/cn",
        "login": "https://cilogon.org/?skin=DataONESandbox",
        "certificate": "client_cert.pem",
        "admin": "sandbox_cnode_cert.pem",
        "cache_db": "sandbox_cache.sql3",
    },
}

def get_logger() -> logging.Logger:
    return logging.getLogger("d1_examples")


def initializeEnvironmentFolders():
    _L = get_logger()
    _L.info("Initializing environment state folders")
    for envname in list(ENVIRONMENTS.keys()):
        _L.info("%s environment", envname)
        env = ENVIRONMENTS[envname]
        fdest = env["home"]
        if not os.path.exists(fdest):
            _L.info("Creating home for %s environment", fdest)
            os.makedirs(fdest)
        fdest = os.path.join(env["home"], CERTIFICATE_FOLDER)
        if not os.path.exists(fdest):
            _L.info("Creating certificate folder for %s environment", fdest)
            os.makedirs(fdest)
            os.chmod(fdest, 0o700)
        fdest = os.path.join(env["home"], CACHE_FOLDER)
        if not os.path.exists(fdest):
            _L.info("Creating cache folder for %s environment", fdest)
            os.makedirs(fdest)


def create_app(test_config=None, log_level=logging.DEBUG) -> Flask:
    # create and configure the app
    app = Flask(__name__, instance_relative_config=True, static_url_path="/static")
    # ensure the instance folder exists
    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    logging.basicConfig(level=log_level)
    _L = get_logger()

    def sendError(req, method, msg, status_code):
        err = "<error"
        err += " request='" + req + "'"
        err += " method='" + method + "'"
        err += ">" + msg + "</error>\n"
        return err, status_code

    def saveRequest(request):
        req_data = {}
        req_data["endpoint"] = request.endpoint
        req_data["method"] = request.method
        req_data["cookies"] = request.cookies
        req_data["data"] = request.data
        req_data["headers"] = dict(request.headers)
        req_data["headers"].pop("Cookie", None)
        req_data["args"] = request.args
        req_data["form"] = request.form
        req_data["remote_addr"] = request.remote_addr
        req_data["values"] = []
        for k in request.values:
            req_data["values"].append([k, request.values[k]])
        files = request.files.getlist("file[]")
        req_data["files"] = files
        return req_data

    @app.route("/version")
    def versionInfo():
        _L.debug("versionInfo call")
        return jsonify(APPINFO)

    @app.route("/", defaults={"path": "index.html"})
    @app.route("/<path:path>")
    @headers({"Access-Control-Allow-Origin": "*"})
    def root(path):
        if path == "favicon.ico":
            return sendError("", request.method, "Not Found", 404)
        return render_template(path)

    @app.route("/ore.html", defaults={"pid": ""})
    @app.route("/ore.html/<path:pid>")
    @headers({"Access-Control-Allow-Origin": "*"})
    def oreProcess(pid):
        _L.debug("ore.html, pid = " + pid)
        return render_template("ore.html", pid=pid)

    @app.route("/status/__ajaxproxy/<path:target>", methods=["GET", "POST"])
    @headers({"Access-Control-Allow-Origin": "*"})
    def proxyNodeStatus(target):
        return proxyNode(target)

    @app.route("/__ajaxproxy/<path:target>", methods=["GET", "POST"])
    @headers({"Access-Control-Allow-Origin": "*"})
    def proxyNode(target):
        if target == "":
            return "<error>/__ajaxproxy/...</error>", 404
        target = requests.utils.unquote(target)
        _L.debug("Requesting URL = %s", target)
        cert = None
        r = None
        if request.method == "GET":
            try:
                r = requests.get(
                    target,
                    stream=True,
                    allow_redirects=False,
                    params=request.args,
                    cert=cert,
                    timeout=10,
                )
            except requests.exceptions.Timeout as e:
                return "<error>/__ajaxproxy/...</error>", 500
            headers = dict(r.headers)
            if r.status_code in [302, 303]:
                r.status_code = 200
        else: #request.method == POST
            data = []
            for k in request.form:
                data.append((k, (k, request.form[k])))

            r = requests.post(
                target,
                stream=True,
                allow_redirects=False,
                params=request.args,
                files=data,
                cert=cert,
            )
            headers = dict(r.headers)
            if r.status_code in [302, 303]:
                r.status_code = 200

        def generate():
            for chunk in r.iter_content(CHUNK_SIZE):
                _L.debug(chunk)
                yield chunk

        # if 'location' in headers:
        #  headers.pop('location', None)
        _L.debug(headers)
        return Response(generate(), status=r.status_code)

    def processResourceMap(ore_text):
        """ """
        oredoc = resource_map.ResourceMap()
        try:
            oredoc.deserialize(data=ore_text, format="xml")
        except Exception as e:
            return sendError("/oreparse", "?", str(e), status_code=500)
        results = {"aggregated": [], "science_metadata": [], "science_data": []}
        results["aggregated"] = oredoc.getAggregatedPids()
        results["science_metadata"] = oredoc.getAggregatedScienceMetadataPids()
        results["science_data"] = oredoc.getAggregatedScienceDataPids()
        return jsonify(results), 200

    @app.route("/oreparse/", methods=["GET", "POST"])
    @headers({"Access-Control-Allow-Origin": "*"})
    def parseResourceMap():
        """
        given GET | POST ore=ORE-Identifier

        Returns: JSON listing:
          aggregated: all PIDs,
          science_metadata: metadata PIDs,
          science_data: data PIDs
        """
        _L.debug("Method = " + request.method)
        _L.debug("Values = " + str(saveRequest(request)))
        if request.method == "GET":
            target = request.values.get("ore", "")
            if target == "":
                return sendError(
                    "/oreparse/", "GET", "No target resource in request path", 404
                )
            _L.debug("Requesting URL = %s", target)
            cert = None
            try:
                r = requests.get(
                    target,
                    allow_redirects=False,
                    params=request.args,
                    cert=cert,
                    timeout=15,
                )
            except requests.exceptions.Timeout as e:
                return sendError(
                    "/oreparse/", "GET", "Request to source timed out", 504
                )
            headers = dict(r.headers)
            if r.status_code in [302, 303]:
                r.status_code = 200
            return processResourceMap(r.content)
        else:  #request.method == "POST":
            ore_doc = None
            ore_stream = request.files.get("ore", None)
            if ore_stream is None:
                ore_doc = request.values.get("ore", None)
            else:
                ore_doc = ore_stream.stream.read()
            if ore_doc is None:
                return sendError(
                    "/oreparse/", "POST", "Expected RDF-XML in ore POST parameter.", 400
                )
            return processResourceMap(ore_doc)
        return sendError("/oreparse/", request.method, "Not supported", 405)

    @app.route(
        "/jsonld/<path:an_id>",
        methods=[
            "GET",
        ],
    )
    @headers({"Access-Control-Allow-Origin": "*"})
    def getJSONLD(an_id):
        """

        Returns:

        """
        an_id = urllib.parse.unquote(an_id)
        resolver = solr_json.IDResolver()
        try:
            data = resolver.getObjectJSONLD(an_id)
        except IndexError as e:
            return f"Not found: {an_id}", 404
        return jsonify(data)

    # Return from create_app()
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    initializeEnvironmentFolders()
    app = create_app()
    app.run(debug=True)
