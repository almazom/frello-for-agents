FROM rust:1-bookworm AS build
WORKDIR /build
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo 'fn main(){}' > src/main.rs && cargo build --locked --release && rm src/main.rs
COPY src/ src/
RUN touch src/main.rs && cargo build --locked --release
FROM debian:bookworm-slim
COPY --from=build /usr/lib/*/libssl.so.3 /usr/lib/*/libcrypto.so.3 /usr/lib/
COPY --from=build /build/target/release/frello-server /usr/local/bin/
USER 65532
ENTRYPOINT ["/usr/local/bin/frello-server"]
