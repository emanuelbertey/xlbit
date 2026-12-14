# cliente_cli — dart_nostr contra ndart

CLI Dart con el cliente clonado `referencia/dart_nostr` (paquete
`nostr_nips` 0.2.0, requiere Dart >=3.11; local 3.14) por path
dependency. No es dependencia del relay.

```sh
# relay local
cd ~/workspace/relay_nostr
dart run bin/relay_nostr.dart 17777 /tmp/relay.db /tmp/identidad.key
# CLI
cd banco/cliente_cli
dart pub get
dart run bin/cliente_cli.dart ws://127.0.0.1:17777
```

Prueba: claves + npub, perfil kind 0, nota kind 1, historial,
en vivo, seguir kind 3 (NIP-02), búsqueda NIP-50 (el `Filter` del
cliente no trae `search`: se arma con `Nip50.searchTextNotes` y
`sendRaw`), DM NIP-17 (gift wrap 1059, AUTH NIP-42 al pedirlo,
descifrado por el destinatario).

Resultado 2026-12-13: todo OK contra ndart local, exit 0.
