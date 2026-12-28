# A small Git server for the dbt staging demo. It holds one sample repository, "shop".
FROM alpine:3.20

RUN apk add --no-cache git git-daemon

COPY commits/ /demo/commits/
COPY demo.sh /usr/local/bin/demo
RUN chmod +x /usr/local/bin/demo && adduser -D git && mkdir /repos && chown git /repos

USER git
VOLUME /repos
EXPOSE 9418

CMD ["demo", "serve"]
