# SkillScan 2.0 - Analisador de Perfis GitHub

Este projeto é uma aplicação web Flask para analisar perfis do GitHub.

## Configuração

1.  Crie um ambiente virtual: `python -m venv .venv`
2.  Ative o ambiente: `source .venv/bin/activate` (Linux/macOS) ou `.venv\Scripts\activate` (Windows)
3.  Instale as dependências: `pip install -r requirements.txt`
4.  Copie o arquivo `.env.example` para `.env` (se existir) ou crie `.env` e preencha as variáveis de ambiente necessárias (veja `config.py` e o exemplo de `.env`).
5.  Crie a pasta `uploads` na raiz do projeto `SkillScan2.0` se ela não existir.

## Execução

Para desenvolvimento:
`flask run`

Ou diretamente:
`python -m resume_analyzer_web.app` (se `if __name__ == '__main__'` estiver no app.py)

Para produção, use um servidor WSGI como Gunicorn.