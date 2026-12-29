"""Caching and download with retries. The cache folder is data/ unless CUNEILOAD_CACHE is set."""
import http.client, os, time, shutil, ssl, urllib.request, urllib.parse

DEFAULT_CACHE = os.environ.get("CUNEILOAD_CACHE", "data")


_CTX = {}


def _context_with_intermediate(url):
    """Some servers (Oracc) omit their intermediate certificate. Fetch it from the
    leaf certificate's AIA 'CA Issuers' link and trust it alongside the system roots.
    Verification stays on: the intermediate must itself chain to a system root."""
    host = urllib.parse.urlsplit(url).hostname
    if host in _CTX:
        return _CTX[host]
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding
    raw = ssl.create_default_context(); raw.check_hostname = False; raw.verify_mode = ssl.CERT_NONE
    # the connection goes through the proxy, if there is one, as the download does
    proxy = None if urllib.request.proxy_bypass(host) else urllib.parse.urlsplit(urllib.request.getproxies().get("https", "")).netloc.split("@")[-1]
    c = http.client.HTTPSConnection(proxy or host, timeout=30, context=raw)
    if proxy: c.set_tunnel(host, 443)
    c.connect(); leaf = x509.load_der_x509_certificate(c.sock.getpeercert(binary_form=True)); c.close()
    aia = leaf.extensions.get_extension_for_class(x509.AuthorityInformationAccess).value
    ctx = ssl.create_default_context()
    try:
        import certifi; ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    for d in aia:
        if d.access_method == x509.oid.AuthorityInformationAccessOID.CA_ISSUERS:
            der = urllib.request.urlopen(d.access_location.value, timeout=30).read()
            try:
                c = x509.load_der_x509_certificate(der)
            except ValueError:
                c = x509.load_pem_x509_certificate(der)
            ctx.load_verify_locations(cadata=c.public_bytes(Encoding.PEM).decode())
    _CTX[host] = ctx
    return ctx


def get_text(url, timeout=60):
    """GET a small page as text, with the same certificate fallback as fetch."""
    try:
        ctx = _CTX.get(urllib.parse.urlsplit(url).hostname)
        return urllib.request.urlopen(url, timeout=timeout, context=ctx).read().decode()
    except Exception as e:
        if "CERTIFICATE_VERIFY_FAILED" not in str(e): raise
        try:
            ctx = _context_with_intermediate(url)
        except Exception as e2:
            raise ConnectionError(f"could not reach {url}: {e} (certificate fallback also failed: {e2})") from e
        return urllib.request.urlopen(url, timeout=timeout, context=ctx).read().decode()


def fetch(url, dest, retries=3, timeout=120, backoff=5):
    """Download url to dest unless dest exists. Writes atomically. Returns dest."""
    if os.path.exists(dest):
        return dest
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    last = None
    for i in range(retries):
        try:
            ctx = _CTX.get(urllib.parse.urlsplit(url).hostname)
            with urllib.request.urlopen(url, timeout=timeout, context=ctx) as r, open(dest + ".part", "wb") as f:
                shutil.copyfileobj(r, f)
            os.replace(dest + ".part", dest)
            return dest
        except Exception as e:  # network errors: retry with backoff
            last = e
            if "CERTIFICATE_VERIFY_FAILED" in str(e) and url.startswith("https:"):
                try:
                    _context_with_intermediate(url)
                except Exception as e2:
                    last = f"{e}; intermediate fetch failed: {e2}"
            if os.path.exists(dest + ".part"): os.remove(dest + ".part")
            time.sleep(backoff * (i + 1))
    raise RuntimeError(f"download failed after {retries} tries: {url}: {last}")
