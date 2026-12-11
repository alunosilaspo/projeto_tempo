import glob
import json
import os
import sqlite3

PASTA_JSONS = os.path.join(
    os.path.dirname(__file__), "..", "dados", "json_diario"
)
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "dados", "weather.db")


def init_db():
  conn = sqlite3.connect(DB_PATH)
  cursor = conn.cursor()
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS previsoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cidade TEXT,
            data TEXT,
            temp_max REAL,
            temp_min REAL,
            umidade REAL,
            condicoes TEXT,
            icon TEXT,
            UNIQUE(cidade, data)
        )
    """)
  conn.commit()
  conn.close()


def consolidar():
  init_db()
  conn = sqlite3.connect(DB_PATH)
  cursor = conn.cursor()

  arquivos = glob.glob(os.path.join(PASTA_JSONS, "*.json"))
  print(f"Processando {len(arquivos)} arquivos JSON...")

  inseridos = 0
  for arq in arquivos:
    with open(arq, "r", encoding="utf-8") as f:
      try:
        conteudo = json.load(f)
        cidade = conteudo.get("resolvedAddress", "Juiz de Fora, BR")
        dias = conteudo.get("days", [])

        for dia in dias:
          cursor.execute(
              """
                        INSERT OR IGNORE INTO previsoes (cidade, data, temp_max, temp_min, umidade, condicoes, icon)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
              (
                  cidade,
                  dia.get("datetime"),
                  dia.get("tempmax"),
                  dia.get("tempmin"),
                  dia.get("humidity"),
                  dia.get("conditions"),
                  dia.get("icon"),
              ),
          )
          if cursor.rowcount > 0:
            inseridos += 1
      except Exception as e:
        print(f"Erro no arquivo {arq}: {e}")

  conn.commit()
  conn.close()
  print(f"Sucesso! {inseridos} registros novos adicionados ao banco de dados.")


if __name__ == "__main__":
  consolidar()