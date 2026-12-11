# 🌦️ Projeto Previsão do Tempo (Weather Pipeline & Dashboard)

> Um pipeline de dados meteorológicos desenvolvido em Python para consumo da API da Visual Crossing, armazenamento estruturado de arquivos JSON, persistência em Banco de Dados Relacional (SQLite) e visualização interativa através de um Dashboard em Streamlit.

---

## 📂 Estrutura do Projeto

O repositório está organizado da seguinte forma:

```text
projeto_tempo/
│
├── app/
│   ├── app.py              # Dashboard interativo (Streamlit + HTML/SVG interativo)
│   └── coletor.py          # Script de Backend/ETL para coleta e salvamento dos dados
│
├── dados/
│   ├── weather.db          # Banco de dados SQLite consolidado (locais, diário, horário, atual, alertas)
│   └── weather_*.json      # Arquivos JSON brutos salvos por localidade
│
├── imagens/
│   └── logo.png            # Logotipo exibido no cabeçalho do dashboard
│
├── notebooks/
│   └── script_api.ipynb    # Notebook exploratório inicial
│
├── .env                    # Variáveis de ambiente (Chave da API - Ignorado pelo Git)
├── .gitignore              # Arquivos e pastas ignorados pelo controle de versão
└── README.md               # Documentação do projeto
```

---

## 🚀 Tecnologias Utilizadas

* **Python 3.x**
* **Streamlit** (Interface gráfica, filtros laterais, tabelas e gráficos web)
* **Pandas** (Manipulação temporal, agregações e conversão de unidades)
* **SQLite3** (Persistência relacional dos dados meteorológicos)
* **Requests** (Consumo da API REST da Visual Crossing)
* **Python-dotenv** (Gerenciamento seguro de variáveis de ambiente)
* **HTML5 / SVG / Base64** (Cabeçalho com logotipo embutido, gráficos interativos e *tooltips* dinâmicos)

---

## ⚙️ Como Configurar e Executar o Projeto

### 1. Pré-requisitos
Certifique-se de ter o Python instalado na sua máquina. Em seguida, clone o repositório e instale as dependências necessárias:

```bash
pip install requests pandas streamlit python-dotenv
```

### 2. Configurando a Chave da API (`.env`)
Crie um arquivo chamado `.env` na raiz do projeto (`projeto_tempo/`) e insira a sua chave da Visual Crossing Weather:

```env
VISUAL_CROSSING_API_KEY=sua_chave_aqui_12345
```

### 3. Executando o Coletor (Backend / ETL)
Para buscar os dados mais recentes na API, atualizar o arquivo JSON bruto e popular o banco de dados `weather.db`, execute a partir da raiz do projeto:

```bash
python app/coletor.py
```

### 4. Executando o Dashboard (Streamlit)
Para abrir a interface de consulta e visualização dos dados meteorológicos no seu navegador, execute:

```bash
streamlit run app/app.py
```

---

## 📊 Funcionalidades

* **Coleta Automatizada:** Requisição estruturada via script para consulta de dados meteorológicos por localidade e atualização do banco SQLite.
* **Armazenamento Híbrido:** Salvamento de respostas brutas em formato `.json` e tabelas relacionais (`weather_locations`, `weather_daily_forecast`, `weather_hourly_forecast`, `weather_current_conditions` e `weather_alerts`).
* **Cabeçalho com Identidade Visual:** Título **"Previsão do Tempo"** centralizado com o logotipo carregado de `imagens/logo.png` em base64 no topo da página, acompanhando a rolagem natural do documento.
* **Painel Principal Interativo:**
  * Seleção de localidade com respeito ao fuso horário local.
  * Alternância de temperatura entre **°C** e **°F**.
  * Resumo dos últimos dias, curva horária de temperatura e probabilidade de chuva, gráfico de precipitação e cartão de alertas meteorológicos com *tooltips* ao passar o mouse.
  * Indicadores laterais de **visibilidade**, **pressão**, **umidade** e **sensação térmica máxima/mínima**.
* **Filtros e Históricos Detalhados:** Filtros na barra lateral por ano, mês, dias específicos e hora, com tabelas e gráficos de histórico diário, registros por hora e alertas meteorológicos.

---

## ✒️ Autor

> Desenvolvido por **Silas Oliveira**.