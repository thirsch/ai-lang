# ai-lang for PHP

Use 64-bit PHP 8.1+ (prefer a supported release). No Python, Composer or
database required. In the extracted directory:

```sh
php ai-lang/jit/cli.php test src var/test
php ai-lang/jit/cli.php run src var/test home::title
php -S 127.0.0.1:8080 -t public public/index.php
```

Open http://127.0.0.1:8080/. Edit `src/home.ai` and reload. The PHP runtime
rebuilds changed modules on demand. If compilation fails, it serves the last
working generation and logs the error. Run the tests separately after editing.

For hosting, expose **only `public/`**. Keep `src/`, `ai-lang/` and `var/`
private. Only trusted developers may upload source. PHP needs write access
to `var/`. Use HTTPS and a web server with front-controller routing.

[Runtime guide](https://github.com/thirsch/ai-lang/tree/main/jit) · MIT (see `LICENSE`)
