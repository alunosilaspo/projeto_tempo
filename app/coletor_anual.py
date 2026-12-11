from datetime import datetime, timedelta
import json
import os
import time
import requests
from dotenv import load_dotenv

# Carrega o .env localizado na raiz do projeto (subindo um nível a partir de 'app/')
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))
API_KEY = os.getenv("VISUAL_CROSSING_API_KEY")

LOCATION = "Juiz de Fora, BR"
UNIT_GROUP = "metric"
LANGUAGE = "pt"

# Define a pasta onde os JSONs diários individuais serão salvos
PASTA_JSONS = os.path.join(
    os.path.dirname(__file__), "..", "dados", "json_diario"
)
os.makedirs(PASTA_JSONS, exist_ok=True)


def coletor_historico_completo():
  if not API_KEY:
    print(
        "Erro: A chave da API (VISUAL_CROSSING_API_KEY) não foi encontrada no"
        " arquivo .env!"
    )
    return

  # DEFINA O ANO DE INÍCIO AQUI (Ex: 2024 ou 2023)
  ANO_INICIAL = 2024
  data_inicio = datetime(ANO_INICIAL, 1, 1)
  data_fim = datetime.now()

  delta = timedelta(days=1)
  atual = data_inicio

  print(
      f"Iniciando coleta histórica para {LOCATION} de"
      f" {data_inicio.strftime('%Y-%m-%d')} até"
      f" {data_fim.strftime('%Y-%m-%d')}..."
  )

  total_baixados = 0
  while atual <= data_fim:
    data_str = atual.strftime("%Y-%m-%d")
    json_path = os.path.join(PASTA_JSONS, f"{data_str}.json")

    # Se o arquivo JSON daquele dia já existir, o script pula para economizar requisições
    if not os.path.exists(json_path):
      url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{LOCATION}/{data_str}/{data_str}?unitGroup={UNIT_GROUP}&contentType=json&lang={LANGUAGE}&key={API_KEY}"

      try:
        response = requests.get(url)
        if response.status_code == 200:
          data = response.json()
          with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
          print(f"[SALVO] {data_str}")
          total_baixados += 1
        elif response.status_code == 429:
          print(
              f"[AVISO 429] Limite de requisições atingido no dia {data_str}."
              " Pausando por segurança..."
          )
          time.sleep(10)  # Pausa maior se bater o limite
        else:
          print(
              f"[ERRO {response.status_code}] Falha ao buscar o dia {data_str}"
          )

        # Pausa de 2 segundos entre cada requisição para respeitar o limite da API gratuita
        time.sleep(2.0)
      except Exception as e:
        print(f"[EXCEÇÃO] Erro no dia {data_str}: {e}")

    atual += delta

  print(
      f"Coleta histórica concluída! {total_baixados} novos arquivos JSON"
      " baixados."
  )


if __name__ == "__main__":
  coletor_historico_completo()