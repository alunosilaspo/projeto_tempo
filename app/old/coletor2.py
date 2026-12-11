from datetime import datetime
import json
import os
import requests
import sqlite3
from dotenv import load_dotenv

# Carrega o arquivo .env localizado na raiz do projeto (subindo um nível de 'app/')
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

# Puxa a chave da variável de ambiente definida no .env
API_KEY = os.getenv("VISUAL_CROSSING_API_KEY")

LOCATION = "Juiz de Fora, BR"
UNIT_GROUP = "metric"
LANGUAGE = "pt"

# Define o caminho para a pasta 'dados' na raiz do projeto
PASTA_DESTINO = os.path.join(os.path.dirname(__file__), "..", "dados")
os.makedirs(PASTA_DESTINO, exist_ok=True)

DB_PATH = os.path.join(PASTA_DESTINO, "weather.db")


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
            icon TEXT
        )
    """)
  conn.commit()
  conn.close()


def salvar_no_banco(cidade, data_json):
  conn = sqlite3.connect(DB_PATH)
  cursor = conn.cursor()

  dias = data_json.get("days", [])

  for dia in dias:
    cursor.execute(
        "SELECT id FROM previsoes WHERE cidade = ? AND data = ?",
        (cidade, dia.get("datetime")),
    )
    existe = cursor.fetchone()

    if not existe:
      cursor.execute(
          """
                INSERT INTO previsoes (cidade, data, temp_max, temp_min, umidade, condicoes, icon)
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

  conn.commit()
  conn.close()


def executar_coleta():
  # Validação se a chave foi encontrada no .env
  if not API_KEY:
    print(
        "Erro: A chave (VISUAL_CROSSING_API_KEY) não foi encontrada no arquivo"
        " .env!"
    )
    return

  hoje = datetime.now()
  primeiro_dia_mes = hoje.replace(day=1)

  data_inicio = primeiro_dia_mes.strftime("%Y-%m-%d")
  data_fim = hoje.strftime("%Y-%m-%d")

  print(
      f"Período calculado: de {data_inicio} até {data_fim} para {LOCATION}..."
  )

  # URL passando a API_KEY carregada pelo dotenv
  url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{LOCATION}/{data_inicio}/{data_fim}?unitGroup={UNIT_GROUP}&contentType=json&lang={LANGUAGE}&key={API_KEY}"

  print("Buscando dados meteorológicos na API...")

  try:
    response = requests.get(url)
    response.raise_for_status()
    data = response.json()

    cidade_limpa = LOCATION.lower().replace(" ", "_").replace(",", "")
    filename_json = os.path.join(PASTA_DESTINO, f"weather_{cidade_limpa}.json")

    with open(filename_json, "w", encoding="utf-8") as f:
      json.dump(data, f, ensure_ascii=False, indent=4)
    print(f"[{LOCATION}] JSON bruto atualizado salvo em: {filename_json}")

    init_db()
    salvar_no_banco(LOCATION, data)
    print(
        f"[{LOCATION}] Dados do período gravados com sucesso no banco SQLite!"
    )

  except requests.exceptions.HTTPError as http_err:
    print(f"Erro HTTP ao buscar dados: {http_err}")
  except Exception as err:
    print(f"Ocorreu um erro inesperado: {err}")


if __name__ == "__main__":
  executar_coleta()