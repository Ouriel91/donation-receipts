# License and third-party notices

[AGPL-3.0-only](LICENSE) applies to original project code within the owner's licensing authority. Keep the license, copyright and warranty notices with copies. Mark modifications and their dates. Supply complete corresponding source when required, including necessary build and installation scripts. When section 13 applies to a modified network version, prominently offer corresponding source to interacting users at no charge. Private user records and credentials are outside the source package.

The [source for this version](https://github.com/Ouriel91/donation-receipts/tree/v0.1.0-beta/ui) includes the installer and hash-locked requirements. [Dependency inventory](DEPENDENCIES.md) lists the 40 separately installed packages, versions and upstream links. Their authors retain their respective rights. No wheels, native libraries, model weights, interpreter, fonts or registry snapshot are distributed in this archive.

## PDF processing

PyMuPDF 2.1 and MuPDF are maintained by Artifex Software, Inc. The Windows wheel declares GNU AGPL 3.0 or an Artifex commercial license. The project uses the open-source route. See [Artifex licensing](https://artifex.com/licensing) and [PyMuPDF](https://pypi.org/project/pymupdf/2.1/). PyMuPDF4LLM and PyMuPDF Layout 2.1 are metadata shims for [integrated components](https://artifex.com/blog/pymupdf-2-0). No commercial entitlement is included.

The upstream PyMuPDF wheel includes MuPDF native code and 17 ONNX files, including 16 layout resources and one OCR decision model. No separate model grant was established. Microsoft ONNX Runtime is [MIT licensed](https://github.com/microsoft/onnxruntime/blob/main/LICENSE). Its three example models are separate from the PyMuPDF files. The runtime license does not grant rights to unrelated weights.

## Redistribution

Repackaging installed dependencies requires separate review. Retain applicable copyright, license, attribution and NOTICE files. Check modified-file notices, applicable source availability including MPL-covered material, and corresponding-source requirements for combined builds. Review embedded components such as OpenBLAS, Microsoft runtime libraries, MuPDF resources and model rights before distributing binaries or weights. The project license does not replace upstream licenses.

Python is installed separately under the [Python license](https://docs.python.org/3/license.html). Google OAuth, Gmail and government data services remain subject to their providers' terms. The project includes no user authorizations or downloaded government records.
