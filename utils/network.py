import socket


def obter_ip_local() -> str:
    """Descobre o endereço IP local (Wi-Fi/LAN) desta máquina na rede."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Não envia pacotes de verdade; apenas consulta a tabela de rotas do SO
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()

    try:
        ip_host = socket.gethostbyname(socket.gethostname())
        if ip_host and not ip_host.startswith("127."):
            return ip_host
    except OSError:
        pass

    return "127.0.0.1"
