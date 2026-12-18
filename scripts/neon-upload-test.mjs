import { Files } from "files-sdk";
import { neon } from "files-sdk/neon";

const files = new Files({ adapter: neon({ bucket: "uploads" }) });
const key = `tests/hello-${Date.now()}.txt`;
const content = `Hello from Neon Object Storage at ${new Date().toISOString()}\n`;

await files.upload(key, content, { contentType: "text/plain" });
console.log("UPLOADED:", key);

const listed = await files.list({ prefix: "tests/" });
console.log("LIST:", JSON.stringify(listed, null, 2));

const file = await files.download(key);
const text = new TextDecoder().decode(new Uint8Array(await file.arrayBuffer()));
console.log("READ BACK:", JSON.stringify(text));
