import requests
import logging
from datetime import datetime
from urllib.parse import quote_plus

from ..config import GITLAB_API_TOKEN
from .github_collector import language_extension_map, common_code_extensions_fallback

logger = logging.getLogger(__name__)

GITLAB_API_URL = "https://gitlab.com/api/v4"
HEADERS = {"PRIVATE-TOKEN": f"{GITLAB_API_TOKEN}"}

_user_data_cache = {}


def get_gitlab_user_data(username: str) -> dict | None:
    """Busca dados do usuário (ID e email) a partir do username e armazena em cache."""
    if username in _user_data_cache:
        return _user_data_cache[username]
    if not username or not GITLAB_API_TOKEN:
        return None

    logger.info(f"Buscando ID e email do usuário GitLab: {username}")
    try:
        response = requests.get(f"{GITLAB_API_URL}/users", headers=HEADERS, params={"username": username}, timeout=10)
        response.raise_for_status()
        users = response.json()
        if users:
            user_data = {
                'id': users[0]['id'],
                # O email do commit pode ser diferente, mas este é um bom fallback
                'email': users[0].get('email'),
                'username': users[0]['username']
            }
            logger.info(f"Dados encontrados para {username}: ID {user_data['id']}")
            _user_data_cache[username] = user_data
            return user_data
        else:
            logger.warning(f"Nenhum usuário GitLab encontrado com o username: {username}")
            return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro de requisição ao buscar ID do usuário GitLab {username}: {e}")
        return None


def get_gitlab_repositories(username: str):
    """Busca e padroniza os repositórios de um usuário GitLab."""
    user_data = get_gitlab_user_data(username)
    if not user_data:
        return {"error": "Usuário GitLab não encontrado.", "details": f"O usuário '{username}' não foi localizado."}

    user_id = user_data['id']
    repos = []
    page = 1
    logger.info(f"Buscando repositórios para o usuário GitLab: {username} (ID: {user_id})")
    while True:
        try:
            params = {"per_page": 100, "page": page, "order_by": "last_activity_at", "membership": "true"}
            response = requests.get(f"{GITLAB_API_URL}/users/{user_id}/projects", headers=HEADERS, params=params,
                                    timeout=15)
            response.raise_for_status()
            current_page_repos = response.json()
            if not current_page_repos:
                break

            for repo in current_page_repos:
                # Padronização do objeto de repositório para ser similar ao do GitHub
                standardized_repo = {
                    'id': repo['id'],
                    'name': repo['name'],
                    'full_name': repo['path_with_namespace'],
                    'description': repo.get('description'),
                    'html_url': repo.get('web_url'),
                    'created_at': repo.get('created_at'),
                    'updated_at': repo.get('last_activity_at'),
                    'languages_url': repo.get('_links', {}).get('self', '') + '/languages',
                    'default_branch': repo.get('default_branch'),
                    'source': 'gitlab'  # Identificador da plataforma
                }
                repos.append(standardized_repo)

            if 'x-next-page' not in response.headers or not response.headers['x-next-page']:
                break
            page += 1
            if page > 5:
                logger.warning(f"Atingido limite de 5 páginas para {username}.")
                break
        except requests.exceptions.RequestException as e:
            logger.error(f"Erro ao buscar repositórios GitLab: {e}")
            return {"error": "Erro de rede ao contatar o GitLab.", "details": str(e)}

    logger.info(f"Total de {len(repos)} repositórios encontrados para {username} no GitLab.")
    _user_data_cache.clear()
    return repos


def get_repo_languages(project_id: int) -> dict[str, int] | None:
    if not project_id: return None
    logger.info(f"Buscando linguagens para o projeto GitLab ID: {project_id}")
    try:
        response = requests.get(f"{GITLAB_API_URL}/projects/{project_id}/languages", headers=HEADERS, timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro ao buscar linguagens para projeto {project_id}: {e}")
        return None


def get_user_commit_activity_for_repo(project_id: int, user_email: str | None, username: str):
    """Busca a atividade de commits de um usuário em um projeto, com paginação."""
    logger.info(f"Buscando commits de '{username}' no projeto GitLab ID '{project_id}'")
    all_commits = []
    page = 1
    while True:
        try:
            # O filtro 'author' pode ser email ou username. Email é mais preciso.
            author_identifier = user_email if user_email else username
            params = {"author": author_identifier, "per_page": 100, "page": page, "all": "true"}
            response = requests.get(f"{GITLAB_API_URL}/projects/{project_id}/repository/commits", headers=HEADERS,
                                    params=params, timeout=20)
            response.raise_for_status()
            page_commits = response.json()
            if not page_commits:
                break

            all_commits.extend(page_commits)

            if 'x-next-page' not in response.headers or not response.headers['x-next-page']:
                break
            page += 1
        except requests.exceptions.RequestException as e:
            logger.error(f"Erro ao buscar commits para projeto {project_id}: {e}")
            return {"error": "Erro ao buscar commits do GitLab.", "details": str(e)}

    if not all_commits:
        return {"commit_count": 0, "first_commit_date": None, "last_commit_date": None, "error": None}

    commit_dates = [datetime.fromisoformat(c['committed_date'].replace('Z', '+00:00')) for c in all_commits]
    commit_dates.sort()

    return {
        "commit_count": len(all_commits),
        "first_commit_date": commit_dates[0].strftime("%Y-%m-%d") if commit_dates else None,
        "last_commit_date": commit_dates[-1].strftime("%Y-%m-%d") if commit_dates else None,
        "error": None
    }


def get_repo_readme_content(project_id: int, default_branch: str) -> str | None:
    """Busca o conteúdo do README, tentando algumas variações de nome."""
    if not project_id or not default_branch: return None

    logger.info(f"Buscando README para projeto GitLab ID: {project_id}")
    readme_variations = ["README.md", "README.txt", "readme.md", "README"]

    # Primeiro, tenta buscar o arquivo diretamente
    for filename in readme_variations:
        encoded_path = quote_plus(filename)
        try:
            url = f"{GITLAB_API_URL}/projects/{project_id}/repository/files/{encoded_path}/raw?ref={default_branch}"
            response = requests.get(url, headers=HEADERS, timeout=10)
            if response.status_code == 200:
                logger.info(f"README '{filename}' encontrado e baixado para projeto {project_id}.")
                return response.text
        except requests.exceptions.RequestException:
            continue  # Tenta o próximo

    logger.warning(f"Nenhum arquivo README padrão encontrado para projeto {project_id}.")
    return None


def get_repo_tree(project_id: int) -> list | None:
    """Busca a árvore de arquivos recursiva de um projeto com paginação."""
    if not project_id: return None
    logger.info(f"Buscando árvore de arquivos para projeto GitLab ID: {project_id}")
    tree_items = []
    page = 1
    while True:
        try:
            params = {"recursive": "true", "per_page": 100, "page": page}
            response = requests.get(f"{GITLAB_API_URL}/projects/{project_id}/repository/tree", headers=HEADERS,
                                    params=params, timeout=25)
            response.raise_for_status()
            current_page_items = response.json()
            if not current_page_items:
                break
            tree_items.extend(current_page_items)
            if 'x-next-page' not in response.headers or not response.headers['x-next-page']:
                break
            page += 1
        except requests.exceptions.RequestException as e:
            logger.error(f"Erro ao buscar árvore de arquivos para projeto {project_id}: {e}")
            return None
    return tree_items


def get_file_content(project_id: int, file_path: str, default_branch: str) -> str | None:
    if not all([project_id, file_path, default_branch]): return None
    encoded_path = quote_plus(file_path)
    try:
        url = f"{GITLAB_API_URL}/projects/{project_id}/repository/files/{encoded_path}/raw?ref={default_branch}"
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        return response.content.decode('utf-8', errors='replace')
    except requests.exceptions.RequestException:
        return None


def get_repo_source_code_samples(project_id: int, main_language: str | None, default_branch: str, max_files: int = 3,
                                 max_file_size_chars: int = 7000) -> dict:
    source_code_samples = {}
    if not project_id or not default_branch: return source_code_samples

    repo_tree_items = get_repo_tree(project_id)
    if not repo_tree_items:
        logger.warning(f"Árvore não obtida para projeto {project_id}. Nenhuma amostra coletada.")
        return {}

    potential_files = []
    ignored_keywords = ['.git/', 'node_modules/', 'vendor/', 'dist/', 'build/', '__pycache__/']
    for item in repo_tree_items:
        if item.get('type') == 'blob' and item.get('path'):
            path = item['path']
            if any(keyword in path for keyword in ignored_keywords) or path.startswith('.'):
                continue
            # GitLab API de 'tree' não fornece o tamanho do arquivo, então o filtro de tamanho é feito após o download.
            potential_files.append(item)

    target_extension = language_extension_map.get(main_language) if main_language else None

    potential_files.sort(key=lambda x: (
        not (target_extension and x['path'].endswith(target_extension)),
        not any(x['path'].endswith(ext) for ext in common_code_extensions_fallback),
        len(x['path'].split('/')),
        x['path']
    ))

    files_fetched_count = 0
    for item in potential_files:
        if files_fetched_count >= max_files: break

        file_path = item['path']
        content = get_file_content(project_id, file_path, default_branch)
        if content:
            if len(content) > max_file_size_chars * 4:  # Heurística para pular arquivos massivos
                logger.info(f"Arquivo {file_path} é muito grande, pulando.")
                continue

            source_code_samples[file_path] = content[:max_file_size_chars]
            files_fetched_count += 1
            logger.info(f"Amostra de código obtida: {file_path} (Projeto ID: {project_id})")

    logger.info(f"Total de {len(source_code_samples)} amostras coletadas para projeto {project_id}.")
    return source_code_samples