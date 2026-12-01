FROM ubuntu:latest
USER root
RUN apt-get update && apt-get install -y curl
ADD . /app
CMD ["/app/run.sh"]
