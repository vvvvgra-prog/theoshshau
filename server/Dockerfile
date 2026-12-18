FROM golang:1.22-alpine AS builder

RUN apk add --no-cache gcc musl-dev libc6-compat

WORKDIR /app

COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN go mod tidy && CGO_ENABLED=1 go build -v -o server .

# ==================== Runtime ====================
FROM alpine:3.19

RUN apk add --no-cache \
    openjdk17-jre-headless \
    gcc musl-dev libc6-compat \
    zip unzip curl bash ca-certificates

ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk
ENV PATH="${JAVA_HOME}/bin:${PATH}"

# نصب apktool
RUN curl -L -o /usr/local/bin/apktool.jar \
    https://github.com/iBotPeaches/Apktool/releases/download/v2.11.0/apktool_2.11.0.jar && \
    printf '#!/bin/sh\njava -jar /usr/local/bin/apktool.jar "$@"\n' > /usr/local/bin/apktool && \
    chmod +x /usr/local/bin/apktool /usr/local/bin/apktool.jar

# نصب Android build-tools (apksigner + zipalign)
RUN curl -L -o /tmp/build-tools.zip \
    https://dl.google.com/android/repository/build-tools_r34-linux.zip && \
    unzip /tmp/build-tools.zip -d /tmp/bt && \
    mkdir -p /opt/android/build-tools && \
    mv /tmp/bt/*/* /opt/android/build-tools/ && \
    rm -rf /tmp/bt /tmp/build-tools.zip && \
    chmod +x /opt/android/build-tools/apksigner /opt/android/build-tools/zipalign && \
    ln -s /opt/android/build-tools/apksigner /usr/local/bin/apksigner && \
    ln -s /opt/android/build-tools/zipalign /usr/local/bin/zipalign

WORKDIR /app

COPY --from=builder /app/server .

RUN mkdir -p templates output icons keystore

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8080}/health || exit 1

CMD ["./server"]
