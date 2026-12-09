import hashlib
import time
import urllib.request
from pathlib import Path

USER_AGENT = "egsupf-research (+https://github.com/uomoathens/egsupf)"


class Fetcher:
    def __init__(self, retries: int = 4, timeout: int = 900):
        self.retries = retries
        self.timeout = timeout

    def _open(self, url: str):
        if "://" not in url:
            path = Path(url)
            if not path.is_file():
                raise FileNotFoundError(f"{url} is not in the private store")
            return open(path, "rb")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        return urllib.request.urlopen(req, timeout=self.timeout)

    def to_file(self, url: str, path: Path) -> str:
        last = None
        for attempt in range(self.retries):
            try:
                digest = hashlib.sha256()
                with self._open(url) as resp, open(path, "wb") as out:
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        digest.update(chunk)
                        out.write(chunk)
                return digest.hexdigest()
            except Exception as exc:
                last = exc
                time.sleep(2 ** attempt)
        raise RuntimeError(f"could not download {url}: {last}")


class LocalFetcher(Fetcher):
    def __init__(self, files: dict):
        super().__init__()
        self.files = {k: Path(v) for k, v in files.items()}

    def to_file(self, url: str, path: Path) -> str:
        if url not in self.files:
            raise RuntimeError(f"could not download {url}: not available")
        data = self.files[url].read_bytes()
        Path(path).write_bytes(data)
        return hashlib.sha256(data).hexdigest()
