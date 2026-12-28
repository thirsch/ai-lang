# SDK third-party notices

The ai-lang source is MIT licensed. Third-party components retain their
own terms. `components.txt` records the build versions and the binary
entries in this platform's CLI. Some notices cover optional components.

- `Python.txt` accompanies the bundled CPython runtime. `CPython.txt` is
  the [Python 3.14 license appendix](https://github.com/python/cpython/blob/3.14/Doc/license.rst),
  including OpenSSL 3 (Apache 2.0), zlib, libmpdec and Unicode notices.
  The CLI packages a subset of the standard library with the application.
- `lark.txt` covers the Lark parser. `pyinstaller.txt` covers PyInstaller,
  including its bootloader exception and runtime hook terms.
- Additional library notices: [bzip2](https://github.com/libarchive/bzip2/blob/bzip2-1.0.8/LICENSE),
  [Expat](https://github.com/libexpat/libexpat/blob/R_2_7_3/expat/COPYING),
  [libffi](https://github.com/libffi/libffi/blob/v3.4.8/LICENSE),
  [liblzma](https://github.com/tukaani-project/xz/blob/v5.8.1/COPYING.0BSD)
  and [Zstandard](https://github.com/facebook/zstd/blob/v1.5.7/LICENSE).
  [SQLite](https://sqlite.org/copyright.html) is in the public domain.
- The Go compiler, standard library and runtime are covered by `go/LICENSE`,
  `go/PATENTS` and notices within `go/src/`. The SDK includes a subset of
  the distribution for compilation. See `go/VERSION` for the upstream version.
- `vendor/modules.txt` lists the Go dependencies for native SQLite builds.
  The `LICENSE*` files under each module directory include the notices for
  the Go bindings and their third-party components. Keep the applicable
  notices with binaries you redistribute, including the Go runtime license.
