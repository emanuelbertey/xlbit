"""Banco Python NIP-43: invite 28935, join 28934, alta 8000,
lista 13534 de self, leave 28936, baja 8001."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evento import crear_evento  # noqa: E402
from relay_local import Cliente, arrancar_relay, info11  # noqa: E402


def main():
    proc, url = arrancar_relay()
    try:
        yo = Cliente(url)
        yo.desafiar(); yo.autenticar()
        join = crear_evento(yo.claves, "", kind=28934,
                            tags=[["-"], ["claim", "no-existe"]])
        ok = yo.publicar(join)
        assert ok[2] is False and ok[3].startswith("restricted:"), ok

        evs, _ = yo.pedir({"kinds": [28935]})
        assert len(evs) == 1, evs
        self_pub = info11(url)["self"]
        assert evs[0]["pubkey"] == self_pub
        claim = [t[1] for t in evs[0]["tags"] if t[0] == "claim"][0]
        join = crear_evento(yo.claves, "", kind=28934,
                            tags=[["-"], ["claim", claim]])
        assert yo.publicar(join)[2] is True

        evs, _ = yo.pedir({"kinds": [8000]})
        assert evs[0]["pubkey"] == self_pub
        evs, _ = yo.pedir({"kinds": [13534]})
        assert any(t[0] == "member" and t[1] == yo.claves.publica
                   for t in evs[0]["tags"]), evs

        leave = crear_evento(yo.claves, "", kind=28936, tags=[["-"]])
        assert yo.publicar(leave)[2] is True
        evs, _ = yo.pedir({"kinds": [8001]})
        assert len(evs) == 1, evs
        evs, _ = yo.pedir({"kinds": [13534]})
        assert not any(t[0] == "member" and t[1] == yo.claves.publica
                       for t in evs[0]["tags"]), evs
        assert 43 in info11(url)["supported_nips"]
        print("NIP-43 banco Python: OK")
    finally:
        proc.terminate(); proc.wait(timeout=10)


if __name__ == "__main__":
    main()
