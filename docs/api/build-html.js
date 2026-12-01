// ASLMS API reference as one self-contained HTML file (design api-reference, decision 8).
// Run from docs/api after `npm ci`: node build-html.js [out.html]
// Reads openapi.json beside this script and inlines it with the pinned ReDoc standalone script (package.json),
// so the file opens offline and makes no request to any server: no external script, style, font or spec URL.
const fs = require("fs");
const path = require("path");

const HERE = __dirname;
const OUT = process.argv[2] || path.join(HERE, "ASLMS_API_Reference.html");
const spec = JSON.parse(fs.readFileSync(path.join(HERE, "openapi.json"), "utf8"));
const redocPath = require.resolve("redoc/bundles/redoc.standalone.js", { paths: [HERE] });
const redocVersion = require(require.resolve("redoc/package.json", { paths: [HERE] })).version;
const redoc = fs.readFileSync(redocPath, "utf8");

// inside a <script> element: no "</" may close it early
const inline = (text) => text.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");

const options = {
  hideDownloadButton: true,
  disableSearch: false,
  expandResponses: "200,201,202",
  jsonSampleExpandLevel: 3,
  requiredPropsFirst: true,
  sortPropsAlphabetically: false,
  pathInMiddlePanel: true,
  hideHostname: true,
  theme: {
    colors: { primary: { main: "#15335A" } },
    typography: {
      fontFamily: "'Segoe UI', Calibri, Arial, sans-serif",
      headings: { fontFamily: "'Segoe UI', Calibri, Arial, sans-serif", fontWeight: "600" },
      code: { fontFamily: "Consolas, 'Courier New', monospace" },
    },
    sidebar: { backgroundColor: "#F6F4EE" },
    rightPanel: { backgroundColor: "#15335A" },
  },
};

const title = `${spec.info.title} - API Reference ${spec.info.version}`;
const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="ReDoc ${redocVersion} (docs/api/build-html.js)">
<title>${title.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</title>
<style>body{margin:0;padding:0;font-family:'Segoe UI',Calibri,Arial,sans-serif}</style>
</head>
<body>
<noscript><p style="padding:2rem">This reference needs JavaScript. The same content is in docs/ASLMS_API_Reference.docx and docs/api/openapi.json.</p></noscript>
<div id="redoc"></div>
<script>${inline(redoc)}</script>
<script>
var spec = ${inline(JSON.stringify(spec))};
Redoc.init(spec, ${JSON.stringify(options)}, document.getElementById("redoc"));
</script>
</body>
</html>
`;
fs.writeFileSync(OUT, html, "utf8");
console.log(`wrote ${OUT} (${Math.round(html.length / 1024)} KB, ReDoc ${redocVersion})`);
