/// Caches acotadas de grupos NIP-29: estado por id (en la
/// sesión) y conjuntos de grupos ocultos por autenticados.
library;

import 'sesion.dart';

/// Cache de [gruposOcultos] por conjunto de autenticados: corre
/// en cada REQ/COUNT/NEG-OPEN y sin cache pagaba 2 SELECT
/// DISTINCT de ids de grupo + recorrer todos los grupos por
/// pedido (5.000 grupos privados/ocultos: REQ kinds[1] limit=1
/// 48,1 ms de mediana, banco/bench_grupos.py). Se invalida con
/// el cache de estado: todo cambio de grupo/membresía/flags pasa
/// por [invalidarCacheGrupo] (moderación, join/leave, metadata
/// 39000-39005, borrado NIP-09, vanish, banevent NIP-86).
final cacheOcultosGrupos =
    Expando<Map<String, ({Set<String> mensajes, Set<String> metadatos})>>(
        'gruposOcultos');

/// Topes de los caches de grupos (LRU, se desaloja el menos
/// usado hace más tiempo). Sin tope crecían para siempre con
/// claves que elige el cliente: `cacheGrupos` se llena con el
/// tag `h` de cualquier EVENT difundido (ids falsos, de hasta
/// ~128 KiB el valor) y `cacheOcultosGrupos` con cada conjunto
/// autenticado nuevo, copiando el set de grupos privados entero
/// por entrada. Medido con banco/bench_cache_grupos.dart:
/// 20.000 ids falsos de 256 caracteres = 20.000 entradas y
/// RSS +39,4 MB; 1.000 conjuntos autenticados con 1.000 grupos
/// privados = RSS +53,2 MB. Desalojar es seguro: el estado se
/// reconstruye de los eventos guardados y el resultado de
/// ocultos se recalcula, igual que tras [invalidarCacheGrupo].
/// 2.048 estados y 64 conjuntos sobran para los grupos y
/// usuarios activos; el resto paga la reconstrucción al volver.
const maxCacheGrupos = 2048;
const maxCacheOcultos = 64;

/// Inserta en un mapa LRU (orden de inserción = antigüedad) y
/// desaloja los más viejos hasta quedar en [tope].
void guardarLruGrupo<K, V>(Map<K, V> cache, K clave, V valor, int tope) {
  cache.remove(clave);
  cache[clave] = valor;
  while (cache.length > tope) {
    cache.remove(cache.keys.first);
  }
}

void invalidarCacheGrupo(Sesion sesion, [String? id]) {
  if (id == null) {
    sesion.cacheGrupos.clear();
  } else {
    sesion.cacheGrupos.remove(id);
  }
  cacheOcultosGrupos[sesion] = null;
}
