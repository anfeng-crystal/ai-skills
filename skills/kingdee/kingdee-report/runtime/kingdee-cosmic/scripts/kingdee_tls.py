"""Per-connection TLS defaults for Kingdee business endpoints. No global SSL changes."""
import ipaddress
import os
import ssl
import urllib.request


_LAN = tuple(ipaddress.ip_network(cidr) for cidr in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '127.0.0.0/8', 'fc00::/7', '::1/128',
))


def private_peer(sock):
    """Check the connected peer, without a separate DNS lookup or environment labels."""
    try:
        ip = ipaddress.ip_address(sock.getpeername()[0].split('%', 1)[0])
    except (AttributeError, IndexError, OSError, TypeError, ValueError):
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in _LAN)


def flag(value):
    """Missing, null and empty settings inherit the next applicable default."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text in ('1', 'true', 'on', 'yes', 'y'):
        return True
    if text in ('0', 'false', 'off', 'no', 'n'):
        return False
    raise ValueError('TLS setting must be true or false')


def _unverified():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


class _DirectContext(ssl.SSLContext):
    def wrap_socket(self, sock, *args, **kwargs):
        # Never change this shared context, even in a pool with mixed DNS answers.
        if private_peer(sock):
            return _unverified().wrap_socket(sock, *args, **kwargs)
        return super().wrap_socket(sock, *args, **kwargs)


def tls_context(skip=None, *, proxy=False, system_ca=False):
    ca = os.environ.get('KINGDEE_CA_FILE') or (os.environ.get('SSL_CERT_FILE') if system_ca else None)
    if ca or flag(os.environ.get('KINGDEE_TLS_VERIFY')) or skip is False or proxy:
        return ssl.create_default_context(cafile=ca or None)
    if skip is True:  # Existing explicit skipSslVerify / --insecure option.
        return _unverified()
    context = _DirectContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return context


class BusinessHTTPS(urllib.request.HTTPSHandler):
    """Make a fresh decision on each hop. A proxy's address is not the target's."""
    def __init__(self, skip=None):
        super().__init__()
        self.skip = skip

    def https_open(self, req):
        proxy = bool(getattr(req, '_tunnel_host', None) or req.has_proxy())
        handler = urllib.request.HTTPSHandler(context=tls_context(self.skip, proxy=proxy))
        return handler.https_open(req)


def business_session(session, skip=None):
    """Configure only sessions created by the calling Skill. Proxies keep Requests defaults."""
    from requests.adapters import HTTPAdapter

    ca = os.environ.get('KINGDEE_CA_FILE')
    if ca:
        session.verify = ca
    elif not (flag(os.environ.get('KINGDEE_TLS_VERIFY')) or skip is False or
              os.environ.get('REQUESTS_CA_BUNDLE') or os.environ.get('CURL_CA_BUNDLE')):
        class DirectAdapter(HTTPAdapter):
            def init_poolmanager(self, *args, **kwargs):
                # Requests supplies the CA bundle for connections outside the LAN.
                kwargs['ssl_context'] = _DirectContext(ssl.PROTOCOL_TLS_CLIENT)
                return super().init_poolmanager(*args, **kwargs)

        session.mount('https://', DirectAdapter())
    return session
