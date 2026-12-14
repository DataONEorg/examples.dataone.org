import logging

import flask
from flaskwebgui import FlaskUI

import d1_examples



def main():
    logging.basicConfig(level=logging.DEBUG)
    d1_examples.initializeEnvironmentFolders()
    app = d1_examples.create_app()
    FlaskUI(app=app, server="flask", width=1024, height=768).run()


if __name__ == "__main__":
    main()
