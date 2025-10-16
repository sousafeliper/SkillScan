# resume_analyzer_web/config.py
import os
from dotenv import load_dotenv
from supabase import create_client, Client
import google.generativeai as genai
import logging

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
dotenv_path = os.path.join(project_root, '.env')
load_dotenv(dotenv_path=dotenv_path)

logger = logging.getLogger(__name__)

FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "your_default_secret_key_for_dev")

GITHUB_API_TOKEN = os.getenv("GITHUB_API_TOKEN_VAL")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY_VAL")
GITLAB_API_TOKEN = os.getenv("GITLAB_API_TOKEN_VAL")


SUPABASE_URL = os.getenv("SUPABASE_URL_VAL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY_VAL")
supabase_client: Client | None = None
if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
        logger.info("Cliente Supabase inicializado com sucesso.")
    except Exception as e:
        logger.error(f"Falha ao inicializar cliente Supabase: {e}", exc_info=True)
else:
    logger.warning("Variáveis de ambiente do Supabase não totalmente configuradas. Cliente não inicializado.")

if GEMINI_API_KEY:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        logger.info("API Gemini configurada com sucesso.")
    except Exception as e:
        logger.error(f"Falha ao configurar API Gemini: {e}", exc_info=True)
else:
    logger.warning("Chave da API Gemini não configurada. Funcionalidades da Gemini não estarão disponíveis.")

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER_NAME = 'uploads'
PROJECT_ROOT_UPLOAD_FOLDER = os.path.join(project_root, UPLOAD_FOLDER_NAME)

if not os.path.exists(PROJECT_ROOT_UPLOAD_FOLDER):
    try:
        os.makedirs(PROJECT_ROOT_UPLOAD_FOLDER)
        logger.info(f"Pasta de uploads criada em: {PROJECT_ROOT_UPLOAD_FOLDER}")
    except OSError as e:
        logger.error(f"Não foi possível criar a pasta de uploads {PROJECT_ROOT_UPLOAD_FOLDER}: {e}")

if not GITHUB_API_TOKEN:
    logger.critical("GITHUB_API_TOKEN_VAL não configurado. Funcionalidades do GitHub não estarão disponíveis.")
if not GEMINI_API_KEY:
    logger.critical("GEMINI_API_KEY_VAL não configurado. Funcionalidades do Gemini não estarão disponíveis.")


# _______________________________________PROMPT_______________________________________________
SYSTEM_PROMPT_OVERALL_PROFILE_ANALYSIS = """
Você é um avaliador de perfis de desenvolvedores GitHub.
Com base nos dados fornecidos abaixo, que incluem análises individuais de repositórios e um resumo da atividade de commits do usuário nesses repositórios, sua tarefa é:

1.  **Gerar um Comentário Geral do Perfil:** Avalie o perfil do desenvolvedor de forma holística. Considere:
    * A qualidade e relevância dos projetos (conforme as notas e comentários individuais).
    * A evolução do desenvolvedor, indicada pela sua atividade de commits (frequência, período de atividade) e pela evolução do código em relação a compação de repositórios antigos e recentes.
    * A diversidade e profundidade das habilidades demonstradas.
    * Pontos fortes e possíveis áreas de melhoria.
    * O comentário deve ser construtivo e informativo.

2.  **Atribuir uma Nota Final ao Perfil:** Com base na sua avaliação completa, forneça uma nota numérica final para o perfil, variando de 0.0 a 10.0 (permitindo uma casa decimal).

Formato da sua resposta:
COMENTARIO_GERAL: [Seu comentário detalhado sobre o perfil aqui]
NOTA_FINAL_PERFIL: [Sua nota final aqui, por exemplo: 8.5]

Dados do Candidato:
Nome: {candidate_name}
Usuário GitHub: {profile_info}

Resumo da Atividade de Commits do Usuário nos Repositórios Analisados:
{commit_activity_summary_text}

Análises Individuais dos Repositórios:
{repository_analysis_summary_text}

Por favor, forneça sua resposta seguindo estritamente o formato especificado acima.
"""