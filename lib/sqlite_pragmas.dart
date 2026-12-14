/// PRAGMAs de velocidad al abrir SQLite (docu oficial sqlite.org).
library;

import 'package:sqlite3/sqlite3.dart';

/// WAL + synchronous=NORMAL: en WAL, NORMAL sincroniza en
/// checkpoint y no en cada commit; un corte de luz puede perder
/// las últimas transacciones pero no corrompe la base
/// (sqlite.org/pragma.html#pragma_synchronous, wal.html).
/// busy_timeout: esperar el lock en vez de SQLITE_BUSY inmediato.
///
/// Probados y NO aplicados (sin mejora medible a 50k filas en
/// banco/bench_cache.dart, la base entra en cache del SO):
/// cache_size=-64000, mmap_size=256MiB, temp_store=MEMORY.
void aplicarPragmasVelocidad(Database db) {
  db.execute('''
    PRAGMA journal_mode = WAL;
    PRAGMA synchronous = NORMAL;
    PRAGMA busy_timeout = 5000;
  ''');
}
