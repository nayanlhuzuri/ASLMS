# Software documentation

`docs/ASLMS_Software_Documentation.docx` is the software documentation for Government submission: an application brochure followed by the formal documentation (sections 1 to 13 and Annexures A to F). It is text only, with no screenshots.

`build.js` generates it with the `docx` npm package (9.5.x). `ref.json` holds the user types and functions read from the seed of the reference data on 13 Dec 2026 (63 functions, 10 user types), with `cases.update_from_court` added on 24 Dec 2026 (row 177; 64 functions) and `admin.sign_in_security` on 28 Dec 2026 (row 209; 65 functions). To regenerate:

```
npm install docx@9.5.1
node build.js ../ASLMS_Software_Documentation.docx
```

The contents page numbers are fixed in `TOC_PAGES` in `build.js`; check them against a rendered copy after any change.
