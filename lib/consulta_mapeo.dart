/// Consulta del mapeo de puerto ya existente en el router
/// (UPnP IGD, acción GetSpecificPortMappingEntry), para no
/// chocar a ciegas con ConflictInMappingEntry (718) al pedir
/// AddPortMapping: `port_forwarder` solo expone isMapped
/// booleano, sin decir a qué IP interna apunta el mapeo, y
/// eso es justo lo que hay que saber para avisar bien.
/// SSDP + SOAP propios, sin dependencias. Si el router no es
/// UPnP (NAT-PMP/PCP) o no responde, devuelve null y el
/// llamador sigue con el pedido de apertura de siempre.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Mapeo TCP ya presente en el router para un puerto externo.
class MapeoPuerto {
  const MapeoPuerto({required this.ipInterna, required this.puertoInterno});

  /// IP interna a la que el router manda el puerto.
  final String ipInterna;

  /// Puerto interno destino.
  final int puertoInterno;
}

/// Consulta el mapeo de [puerto] en el router; null si no hay
/// mapeo o no se pudo consultar. Inyectable para testear.
typedef ConsultarMapeo = Future<MapeoPuerto?> Function(int puerto);

final _serviciosAceptados = RegExp(
    r'urn:schemas-upnp-org:service:WAN(?:IP|PPP)Connection:[12]');

/// Del XML de descripción del gateway saca la URL de control
/// del servicio WANIPConnection/WANPPPConnection, resuelta
/// contra [ubicacion] (la LOCATION del SSDP).
Uri? extraerControlUrl(String xml, Uri ubicacion) {
  for (final servicio
      in RegExp(r'<service>(.*?)</service>', dotAll: true)
          .allMatches(xml)) {
    final bloque = servicio.group(1)!;
    final tipo = RegExp(r'<serviceType>([^<]+)</serviceType>')
        .firstMatch(bloque)
        ?.group(1)
        ?.trim();
    if (tipo == null || !_serviciosAceptados.hasMatch(tipo)) continue;
    final control = RegExp(r'<controlURL>([^<]+)</controlURL>')
        .firstMatch(bloque)
        ?.group(1)
        ?.trim();
    if (control == null || control.isEmpty) continue;
    return ubicacion.resolve(control);
  }
  return null;
}

/// Tipo de servicio WAN declarado en el XML, para el
/// SOAPAction. Null si no hay ninguno aceptado.
String? extraerTipoServicio(String xml) {
  for (final m
      in RegExp(r'<serviceType>([^<]+)</serviceType>').allMatches(xml)) {
    final tipo = m.group(1)!.trim();
    if (_serviciosAceptados.hasMatch(tipo)) return tipo;
  }
  return null;
}

/// Parsea la respuesta SOAP de GetSpecificPortMappingEntry.
/// Un Fault (714 = no hay mapeo) o algo ilegible da null.
MapeoPuerto? parsearMapeoSoap(String xml) {
  if (xml.contains('Fault') || xml.contains('errorCode')) return null;
  final ip = RegExp(r'<NewInternalClient>([^<]+)</NewInternalClient>')
      .firstMatch(xml)
      ?.group(1)
      ?.trim();
  final puerto = int.tryParse(
      RegExp(r'<NewInternalPort>(\d+)</NewInternalPort>')
              .firstMatch(xml)
              ?.group(1) ??
          '');
  if (ip == null || ip.isEmpty || puerto == null) return null;
  return MapeoPuerto(ipInterna: ip, puertoInterno: puerto);
}

/// Consulta real: SSDP para encontrar el gateway, descripción
/// XML para el controlURL y SOAP GetSpecificPortMappingEntry.
/// Todo acotado por [timeout]; cualquier fallo da null.
Future<MapeoPuerto?> consultarMapeoUpnp(int puerto,
    {Duration timeout = const Duration(seconds: 4)}) async {
  try {
    final ubicacion = await _descubrirUbicacion(timeout);
    if (ubicacion == null) return null;
    final cliente = HttpClient()..connectionTimeout = timeout;
    try {
      final descripcion = await _get(cliente, ubicacion, timeout);
      if (descripcion == null) return null;
      final control = extraerControlUrl(descripcion, ubicacion);
      final tipo = extraerTipoServicio(descripcion);
      if (control == null || tipo == null) return null;
      final soap = '<?xml version="1.0"?>'
          '<SOAP-ENV:Envelope '
          'xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
          'SOAP-ENV:encodingStyle='
          '"http://schemas.xmlsoap.org/soap/encoding/">'
          '<SOAP-ENV:Body>'
          '<m:GetSpecificPortMappingEntry xmlns:m="$tipo">'
          '<NewRemoteHost></NewRemoteHost>'
          '<NewExternalPort>$puerto</NewExternalPort>'
          '<NewProtocol>TCP</NewProtocol>'
          '</m:GetSpecificPortMappingEntry>'
          '</SOAP-ENV:Body></SOAP-ENV:Envelope>';
      final pedido = await cliente.postUrl(control).timeout(timeout);
      pedido.headers.contentType =
          ContentType('text', 'xml', charset: 'utf-8');
      pedido.headers
          .set('SOAPAction', '"$tipo#GetSpecificPortMappingEntry"');
      pedido.write(soap);
      final respuesta = await pedido.close().timeout(timeout);
      final cuerpo =
          await respuesta.transform(utf8.decoder).join().timeout(timeout);
      return parsearMapeoSoap(cuerpo);
    } finally {
      cliente.close(force: true);
    }
  } catch (_) {
    return null;
  }
}

Future<String?> _get(HttpClient cliente, Uri url, Duration timeout) async {
  final pedido = await cliente.getUrl(url).timeout(timeout);
  final respuesta = await pedido.close().timeout(timeout);
  if (respuesta.statusCode != 200) return null;
  return respuesta.transform(utf8.decoder).join().timeout(timeout);
}

/// M-SEARCH SSDP al grupo 239.255.255.250:1900 y devuelve la
/// primera LOCATION de un InternetGatewayDevice.
Future<Uri?> _descubrirUbicacion(Duration timeout) async {
  final socket =
      await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
  try {
    const mensaje = 'M-SEARCH * HTTP/1.1\r\n'
        'HOST: 239.255.255.250:1900\r\n'
        'ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n'
        'MAN: "ssdp:discover"\r\n'
        'MX: 2\r\n\r\n';
    socket.send(utf8.encode(mensaje),
        InternetAddress('239.255.255.250'), 1900);
    final completer = Completer<Uri?>();
    final sub = socket.listen((evento) {
      if (evento != RawSocketEvent.read || completer.isCompleted) return;
      final datagrama = socket.receive();
      if (datagrama == null) return;
      final texto = utf8.decode(datagrama.data, allowMalformed: true);
      final m = RegExp(r'^LOCATION:\s*(\S+)',
              caseSensitive: false, multiLine: true)
          .firstMatch(texto);
      final url = m == null ? null : Uri.tryParse(m.group(1)!);
      if (url != null && url.host.isNotEmpty) completer.complete(url);
    });
    try {
      return await completer.future.timeout(timeout, onTimeout: () => null);
    } finally {
      await sub.cancel();
    }
  } finally {
    socket.close();
  }
}
