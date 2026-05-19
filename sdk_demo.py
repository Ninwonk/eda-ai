import sys; sys.path.insert(0,'sdks/python')
from web.server import SdkWebServer

SdkWebServer().start()
input('SDK server is running. Open http://127.0.0.1:52080')