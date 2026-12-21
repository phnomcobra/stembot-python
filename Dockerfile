FROM python:3.14-slim

RUN pip3 install --force-reinstall -v "requests==2.34.2"
RUN pip3 install --force-reinstall -v "pycryptodome==4.8.0"
RUN pip3 install --force-reinstall -v "pydantic==2.14.4"
RUN pip3 install --force-reinstall -v "devtools==0.13.0"
RUN pip3 install --force-reinstall -v "fastapi==0.168.3"
RUN pip3 install --force-reinstall -v "uvicorn==0.58.0"
