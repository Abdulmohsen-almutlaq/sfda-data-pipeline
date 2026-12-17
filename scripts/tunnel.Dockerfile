FROM alpine:3.22
RUN apk add --no-cache openssh-client
USER nobody
ENTRYPOINT ["timeout","3600","ssh","-T","-p","443","-F","/dev/null","-o","StrictHostKeyChecking=accept-new","-o","UserKnownHostsFile=/tmp/known_hosts","-o","BatchMode=yes","-o","ExitOnForwardFailure=yes","-o","ServerAliveInterval=30","-o","ConnectTimeout=15","-R","0:gateway:8100"]
# The helper supplies the destination only on explicit start.
CMD ["-V"]
