# Windows runtime inventory

Python 3.14.5 x64. These are the installed runtime packages, excluding pip. License fields are publisher metadata and are not clearance. See [third-party notices](THIRD_PARTY_NOTICES.md) for packaging scope.

| Package | Version | Declared license | License or notice files detected |
|---|---|---|---:|
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | MPL-2.0 | 1 |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 | 1 |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/3.5.3/) | 3.5.3 | MIT | 1 |
| [cryptography](https://pypi.org/project/cryptography/51.0.1/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause | 3 |
| [et_xmlfile](https://pypi.org/project/et_xmlfile/2.0.0/) | 2.0.0 | MIT | 2 |
| [flatbuffers](https://pypi.org/project/flatbuffers/26.12.11/) | 26.12.11 | Apache 2.0 | 1 |
| [google-api-core](https://pypi.org/project/google-api-core/2.46.2/) | 2.46.2 | Apache 2.0 | 1 |
| [google-api-python-client](https://pypi.org/project/google-api-python-client/2.204.1/) | 2.204.1 | Apache 2.0 | 1 |
| [google-auth](https://pypi.org/project/google-auth/2.63.7/) | 2.63.7 | Apache 2.0 | 1 |
| [google-auth-httplib2](https://pypi.org/project/google-auth-httplib2/0.4.4/) | 0.4.4 | Apache 2.0 | 1 |
| [google-auth-oauthlib](https://pypi.org/project/google-auth-oauthlib/1.6.0/) | 1.6.0 | Apache 2.0 | 1 |
| [googleapis-common-protos](https://pypi.org/project/googleapis-common-protos/1.76.0/) | 1.76.0 | Apache-2.0 | 1 |
| [httplib2](https://pypi.org/project/httplib2/0.32.1/) | 0.32.1 | MIT | 1 |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause | 1 |
| [networkx](https://pypi.org/project/networkx/3.7/) | 3.7 | BSD-3-Clause | 1 |
| [numpy](https://pypi.org/project/numpy/2.5.5/) | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 19 |
| [oauthlib](https://pypi.org/project/oauthlib/4.0.1/) | 4.0.1 | BSD-3-Clause | 1 |
| [onnxruntime](https://pypi.org/project/onnxruntime/1.32.0/) | 1.32.0 | MIT License | 2 |
| [openpyxl](https://pypi.org/project/openpyxl/3.1.5/) | 3.1.5 | MIT | 1 |
| [opentelemetry-api](https://pypi.org/project/opentelemetry-api/1.46.2/) | 1.46.2 | Apache-2.0 | 1 |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause | 3 |
| [proto-plus](https://pypi.org/project/proto-plus/1.29.0/) | 1.29.0 | Apache 2.0 | 1 |
| [protobuf](https://pypi.org/project/protobuf/7.37.0/) | 7.37.0 | BSD-3-Clause | 1 |
| [psutil](https://pypi.org/project/psutil/7.2.2/) | 7.2.2 | BSD-3-Clause | 1 |
| [pyasn1](https://pypi.org/project/pyasn1/0.6.5/) | 0.6.5 | BSD-2-Clause | 1 |
| [pyasn1_modules](https://pypi.org/project/pyasn1_modules/0.4.2/) | 0.4.2 | BSD | 1 |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause | 1 |
| [pymupdf](https://pypi.org/project/pymupdf/2.1/) | 2.1 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License | 1 |
| [pymupdf4llm](https://pypi.org/project/pymupdf4llm/2.1/) | 2.1 | Review required | 0 |
| [pymupdf_layout](https://pypi.org/project/pymupdf_layout/2.1/) | 2.1 | Review required | 0 |
| [pyparsing](https://pypi.org/project/pyparsing/3.3.4/) | 3.3.4 | MIT | 1 |
| [pypdf](https://pypi.org/project/pypdf/6.21.4/) | 6.21.4 | BSD-3-Clause | 1 |
| [PyYAML](https://pypi.org/project/PyYAML/6.0.5/) | 6.0.5 | MIT | 1 |
| [requests](https://pypi.org/project/requests/2.34.2/) | 2.34.2 | Apache-2.0 | 2 |
| [requests-oauthlib](https://pypi.org/project/requests-oauthlib/2.0.0/) | 2.0.0 | ISC | 1 |
| [tabulate](https://pypi.org/project/tabulate/0.10.0/) | 0.10.0 | MIT | 1 |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 | 1 |
| [tzdata](https://pypi.org/project/tzdata/2026.6/) | 2026.6 | Apache-2.0 | 2 |
| [uritemplate](https://pypi.org/project/uritemplate/4.2.0/) | 4.2.0 | BSD 3-Clause OR Apache-2.0 | 1 |
| [urllib3](https://pypi.org/project/urllib3/2.8.1/) | 2.8.1 | MIT | 1 |

## Windows wheel audit

All 40 wheel digests matched the lock. Archive inspection identified 92 files with notice, attribution or license names and 59 native artifacts including extensions and import libraries. Native distributions include cffi, charset-normalizer, cryptography, NumPy, ONNX Runtime, protobuf, psutil, PyMuPDF and PyYAML. PyMuPDF 2.1 contains 17 ONNX weights. ONNX Runtime 1.32.0 includes three example ONNX datasets. No standalone font files with TTF, OTF, CFF or WOFF extensions were found. This cannot exclude embedded fonts or resources. Review the exact wheels again if any pin changes.
