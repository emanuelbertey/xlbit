/// Elección del puerto wss al arrancar (Emanuel 2026-12-14:
/// en su router 443/80 están en conflicto). El puerto sale de
/// [red] wss_puerto (default 443); si al pedirlo por UPnP hay
/// conflicto con un mapeo hacia otra máquina y era el 443, se
/// reintenta solo con 8443 y la dirección pública queda
/// wss://<subdominio>.duckdns.org:8443. El 80 sigue haciendo
/// falta para el desafío HTTP-01 de Let's Encrypt: el DNS-01
/// con el token DuckDNS requeriría el plugin caddy-dns/duckdns,
/// que no viene en el binario oficial de Caddy (habría que
/// compilar un Caddy propio con xcaddy), así que no se mete.
library;

import 'abrir_puerto.dart';

/// Puerto alternativo cuando el 443 está en conflicto.
const puertoWssAlternativo = 8443;

/// Decide el puerto wss efectivo pidiéndolo al router con
/// [abrir] (UPnP). Sin conflicto queda el configurado; con
/// conflicto en 443 cae a 8443; si 8443 también está en
/// conflicto, avisa y queda 8443 igual (Caddy escucha ahí y
/// el mapeo se puede liberar en el router). Un fallo que no
/// es conflicto (sin router compatible, timeout) no cambia
/// el puerto: puede haber forward manual.
Future<int> elegirPuertoWss({
  required int configurado,
  required Future<ResultadoAbrirPuerto> Function(int puerto) abrir,
  void Function(String mensaje)? avisar,
}) async {
  final resultado = await abrir(configurado);
  if (resultado != ResultadoAbrirPuerto.conflicto ||
      configurado != 443) {
    return configurado;
  }
  avisar?.call('UPnP: el 443 está en conflicto en el router; '
      'reintento con el puerto $puertoWssAlternativo para wss');
  final alternativo = await abrir(puertoWssAlternativo);
  if (alternativo == ResultadoAbrirPuerto.conflicto) {
    avisar?.call('UPnP: el $puertoWssAlternativo también está '
        'mapeado hacia otra máquina; la dirección wss queda '
        'en :$puertoWssAlternativo pero desde afuera no va a '
        'entrar hasta que liberes uno de los dos mapeos en el '
        'router o pongas otro [red] wss_puerto en relay.toml');
  }
  return puertoWssAlternativo;
}
