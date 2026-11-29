/**
 * Test only: serves the web app over https for WebKit, which does not keep the secure
 * sign-in cookie over plain http. The certificate is made fresh and trusted by nobody.
 */
import http from "node:http";
import https from "node:https";

import selfsigned from "selfsigned";

const TARGET = { host: "127.0.0.1", port: 3100 };
const PORT = 3101;

const made = await selfsigned.generate([{ name: "commonName", value: "127.0.0.1" }], {
  keySize: 2048,
});

https
  .createServer({ key: made.private, cert: made.cert }, (request, response) => {
    const forwarded = http.request(
      {
        ...TARGET,
        method: request.method,
        path: request.url,
        headers: { ...request.headers, "x-forwarded-proto": "https" },
      },
      (answer) => {
        response.writeHead(answer.statusCode ?? 502, answer.headers);
        answer.pipe(response);
      },
    );
    forwarded.on("error", () => {
      if (!response.headersSent) response.writeHead(502);
      response.end();
    });
    request.pipe(forwarded);
  })
  .listen(PORT, "127.0.0.1");
