import requests
import logging
from datetime import datetime

from ..config import GITHUB_API_TOKEN

logger = logging.getLogger(__name__)

language_extension_map = {
    "Python": ".py", "JavaScript": ".js", "Java": ".java", "HTML": ".html",
    "CSS": ".css", "TypeScript": ".ts", "C#": ".cs", "C++": ".cpp", "CPP": ".cpp",
    "C": ".c", "Go": ".go", "Ruby": ".rb", "PHP": ".php", "Swift": ".swift",
    "Kotlin": ".kt", "Rust": ".rs", "Scala": ".scala", "Shell": ".sh", "Lua": ".lua",
    "Objective-C": ".m", "Perl": ".pl",
    "Jupyter Notebook": ".ipynb"
}

common_code_extensions_fallback = [
    '.py', '.js', '.java', '.html', '.css', '.ts', '.cs', '.cpp', '.c',
    '.go', '.rb', '.php', '.ipynb',
]


def get_github_repositories(username: str):
    if not username:
        logger.error("Nome de usuário do GitHub não fornecido para get_github_repositories.")
        return []
    if not GITHUB_API_TOKEN:
        logger.error("Token da API do GitHub não configurado.")
        return {"error": "Token da API do GitHub não configurado.",
                "details": "A aplicação não pode buscar repositórios."}

    repos_url = f"https://api.github.com/users/{username}/repos?per_page=100&sort=updated&direction=desc"
    headers = {
        "Authorization": f"Bearer {GITHUB_API_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    repos = []
    page = 1
    logger.info(f"Buscando repositórios para o usuário GitHub: {username}")
    while True:
        try:
            response = requests.get(f"{repos_url}&page={page}", headers=headers, timeout=15)
            response.raise_for_status()
            current_page_repos = response.json()
            if not current_page_repos:
                break
            repos.extend(current_page_repos)
            if len(current_page_repos) < 100:
                break
            page += 1
            if page > 5:
                logger.warning(f"Atingido limite de 5 páginas (500 repos) para {username}.")
                break
        except requests.exceptions.HTTPError as e:
            logger.error(
                f"Erro HTTP {e.response.status_code} ao buscar repositórios para {username}: {e.response.text}")
            if e.response.status_code == 404:
                return [] # Usuário não encontrado ou sem repositórios públicos
            return {"error": f"Erro na API do GitHub ({e.response.status_code})", "details": e.response.text}
        except requests.exceptions.RequestException as e:
            logger.error(f"Erro de requisição ao buscar repositórios para {username}: {e}")
            return {"error": "Erro de rede ao contatar o GitHub.", "details": str(e)}
    logger.info(f"Total de {len(repos)} repositórios encontrados para {username}.")
    return repos


def get_user_commit_activity_for_repo(github_username: str, repo_full_name: str):
    if not github_username or not repo_full_name:
        logger.error("Nome de usuário ou nome completo do repositório não fornecido para commit activity.")
        return {"error": "Dados insuficientes para buscar atividade de commits."}
    if not GITHUB_API_TOKEN:
        logger.error("Token da API do GitHub não configurado para commit activity.")
        return {"error": "Token API GitHub não configurado."}

    commits_url = f"https://api.github.com/repos/{repo_full_name}/commits?author={github_username}&per_page=100"
    headers = {
        "Authorization": f"Bearer {GITHUB_API_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    logger.info(f"Buscando atividade de commits de '{github_username}' em '{repo_full_name}'")
    all_commits = []
    page = 1
    while True:
        try:
            # A URL busca todos os commits, sem o filtro '?author='
            response = requests.get(f"https://api.github.com/repos/{repo_full_name}/commits?page={page}&per_page=100",
                                    headers=headers, timeout=20)
            response.raise_for_status()
            page_commits = response.json()
            if not page_commits:
                break

            # CORREÇÃO CONFIRMADA: Itera sobre os commits e verifica o autor de cada um
            for commit in page_commits:
                if commit.get('author') and commit.get('author').get('login') == github_username:
                    all_commits.append(commit)

            if len(page_commits) < 100:
                break
            page += 1
            if page > 5:
                logger.warning(f"Limitando a análise de commits a 500 para {repo_full_name}.")
                break
        except requests.exceptions.HTTPError as e:
            logger.error(
                f"Erro HTTP {e.response.status_code} ao buscar commits para {repo_full_name}: {e.response.text}")
            return {"error": f"Erro API GitHub ({e.response.status_code}) ao buscar commits.",
                    "details": str(e.response.text)}
        except requests.exceptions.RequestException as e:
            logger.error(f"Erro de requisição ao buscar commits para {repo_full_name}: {e}")
            return {"error": "Erro de rede ao buscar commits.", "details": str(e)}

    if not all_commits:
        return {"commit_count": 0, "first_commit_date": None, "last_commit_date": None}

    commit_dates = [
        datetime.strptime(commit['commit']['author']['date'], "%Y-%m-%dT%H:%M:%SZ")
        for commit in all_commits if commit.get('commit') and commit['commit'].get('author')
    ]
    commit_dates.sort()

    return {
        "commit_count": len(all_commits),
        "first_commit_date": commit_dates[0].strftime("%Y-%m-%d") if commit_dates else None,
        "last_commit_date": commit_dates[-1].strftime("%Y-%m-%d") if commit_dates else None,
        "error": None
    }


def get_repo_readme_content(repo_full_name: str):
    if not repo_full_name:
        logger.error("Nome completo do repositório não fornecido para get_repo_readme_content.")
        return None
    if not GITHUB_API_TOKEN:
        logger.error("Token da API do GitHub não configurado para get_repo_readme_content.")
        return "ERRO_TOKEN_API"

    readme_url = f"https://api.github.com/repos/{repo_full_name}/readme"
    headers = {
        "Authorization": f"Bearer {GITHUB_API_TOKEN}",
        "Accept": "application/vnd.github.v3.raw",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    logger.info(f"Buscando README para: {repo_full_name}")
    try:
        response = requests.get(readme_url, headers=headers, timeout=10)
        response.raise_for_status()
        return response.text
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            logger.warning(f"README não encontrado (404) para {repo_full_name}.")
            return None
        logger.error(f"Erro HTTP {e.response.status_code} ao buscar README para {repo_full_name}: {e.response.text}")
        return f"ERRO_HTTP_README_{e.response.status_code}"
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro de requisição ao buscar README para {repo_full_name}: {e}")
        return "ERRO_REDE_README"
    return None


def get_repo_tree(repo_full_name: str, headers: dict):
    repo_info_url = f"https://api.github.com/repos/{repo_full_name}"
    try:
        repo_info_response = requests.get(repo_info_url, headers=headers, timeout=10)
        repo_info_response.raise_for_status()
        default_branch = repo_info_response.json().get('default_branch')
        if not default_branch:
            logger.warning(f"Não foi possível determinar a branch padrão para {repo_full_name}.")
            return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro ao buscar informações do repositório {repo_full_name} para obter branch padrão: {e}")
        return None
    except Exception as e_json:
        logger.error(f"Erro ao processar JSON de info do repo {repo_full_name}: {e_json}")
        return None

    tree_url = f"https://api.github.com/repos/{repo_full_name}/git/trees/{default_branch}?recursive=1"
    logger.info(f"Buscando árvore de arquivos recursiva para {repo_full_name} (branch: {default_branch})")
    try:
        response = requests.get(tree_url, headers=headers, timeout=25)
        response.raise_for_status()
        tree_data = response.json()
        if tree_data.get("truncated"):
            logger.warning(
                f"A árvore de arquivos para {repo_full_name} foi truncada pela API do GitHub (muito grande).")
        return tree_data.get('tree', [])
    except requests.exceptions.HTTPError as e:
        logger.error(
            f"Erro HTTP ao buscar árvore de arquivos para {repo_full_name}: {e.response.status_code} - {e.response.text}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro de requisição ao buscar árvore de arquivos para {repo_full_name}: {e}")
    except Exception as e_json_tree:
        logger.error(f"Erro ao processar JSON da árvore de arquivos de {repo_full_name}: {e_json_tree}")
    return None


def get_file_content_via_download_url(content_api_url: str, headers_for_json_api: dict, timeout_sec: int = 10):
    try:
        info_response = requests.get(content_api_url, headers=headers_for_json_api, timeout=timeout_sec)
        info_response.raise_for_status()
        file_info = info_response.json()
        download_url = file_info.get('download_url')

        if download_url:
            raw_content_headers = {
                "Accept": "application/vnd.github.v3.raw",
                "Authorization": headers_for_json_api.get("Authorization")
            }
            file_response = requests.get(download_url, headers=raw_content_headers, timeout=timeout_sec)
            file_response.raise_for_status()
            return file_response.content.decode('utf-8', errors='replace')
        else:
            logger.warning(f"Arquivo em {content_api_url} não possui 'download_url'.")
            return None
    except requests.exceptions.HTTPError as e_content:
        logger.warning(f"Erro HTTP {e_content.response.status_code} ao obter info/conteúdo de {content_api_url}.")
    except requests.exceptions.RequestException as e_req_content:
        logger.warning(f"Erro de requisição ao obter info/conteúdo de {content_api_url}: {e_req_content}")
    except Exception as e_gen_content:
        logger.error(f"Erro inesperado ao processar {content_api_url}: {e_gen_content}", exc_info=False)
    return None


def get_repo_source_code_samples(repo_full_name: str, main_language: str | None, max_files: int = 3,
                                 max_file_size_chars: int = 7000):
    if not repo_full_name or not GITHUB_API_TOKEN:
        logger.error(
            f"Dados insuficientes para buscar amostras de código: repo_full_name='{repo_full_name}', token_present={bool(GITHUB_API_TOKEN)}")
        return {}

    api_headers = {
        "Authorization": f"Bearer {GITHUB_API_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    source_code_samples = {}
    files_fetched_count = 0
    target_extension = language_extension_map.get(main_language) if main_language else None
    logger.info(
        f"Buscando arquivos para {repo_full_name} (recursivo). Lang principal: {main_language}, Ext: {target_extension}, Max arquivos: {max_files}")

    repo_tree_items = get_repo_tree(repo_full_name, api_headers)
    if not repo_tree_items:
        logger.warning(f"Árvore de arquivos não obtida para {repo_full_name}. Nenhuma amostra de código será coletada.")
        return {}

    potential_files_to_fetch = []
    for item in repo_tree_items:
        if item.get('type') == 'blob' and item.get('path'):
            file_path = item['path']
            ignored_paths_keywords = ['.git/', 'node_modules/', 'vendor/', 'dist/', 'build/', '__pycache__/']
            if any(keyword in file_path for keyword in ignored_paths_keywords) or file_path.startswith('.'):
                continue

            if item.get('size', 0) == 0: continue
            if item.get('size', float('inf')) > max_file_size_chars * 4:
                logger.info(f"Arquivo {file_path} ({item['size']} bytes) excede limite heurístico de tamanho, pulando.")
                continue
            potential_files_to_fetch.append(item)

    sorted_files_to_try = sorted(potential_files_to_fetch, key=lambda x: (
        not (target_extension and x['path'].endswith(target_extension)),
        not any(x['path'].endswith(ext) for ext in common_code_extensions_fallback),
        len(x['path'].split('/')),
        x['path']
    ))

    logger.debug(
        f"Total de {len(sorted_files_to_try)} arquivos potenciais após filtro e ordenação para {repo_full_name}.")

    for item in sorted_files_to_try:
        if files_fetched_count >= max_files:
            break

        file_path = item['path']
        is_target_lang = target_extension and file_path.endswith(target_extension)
        is_fallback_lang = any(file_path.endswith(ext) for ext in common_code_extensions_fallback)

        if is_target_lang or is_fallback_lang:
            log_reason = "linguagem principal" if is_target_lang else "fallback"
            logger.info(f"Tentando buscar conteúdo de: {file_path} ({log_reason})")

            content_api_url = f"https://api.github.com/repos/{repo_full_name}/contents/{file_path}"
            file_content = get_file_content_via_download_url(content_api_url, api_headers)

            if file_content:
                source_code_samples[file_path] = file_content[:max_file_size_chars]
                files_fetched_count += 1
            else:
                logger.debug(f"Não foi possível obter conteúdo para {file_path}.")

    if not source_code_samples:
        logger.info(
            f"Nenhuma amostra de código fonte encontrada/buscada para {repo_full_name} com os critérios (busca recursiva).")
    else:
        logger.info(f"Amostras de código obtidas para {repo_full_name}: {list(source_code_samples.keys())}")
    return source_code_samples


def get_repo_languages(repo_full_name: str) -> dict[str, int] | None:
    if not repo_full_name or not GITHUB_API_TOKEN:
        logger.error(
            f"Dados insuficientes para buscar linguagens: repo_full_name='{repo_full_name}', token_present={bool(GITHUB_API_TOKEN)}")
        return None

    languages_url = f"https://api.github.com/repos/{repo_full_name}/languages"
    headers = {
        "Authorization": f"Bearer {GITHUB_API_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    logger.info(f"Buscando linguagens para o repositório: {repo_full_name}")
    try:
        response = requests.get(languages_url, headers=headers, timeout=10)
        response.raise_for_status()
        languages_data = response.json()
        if languages_data:
            logger.info(f"Linguagens encontradas para {repo_full_name}: {list(languages_data.keys())}")
        else:
            logger.info(f"Nenhuma linguagem (segundo API) detectada para {repo_full_name}.")
        return languages_data
    except requests.exceptions.HTTPError as e:
        logger.error(
            f"Erro HTTP ao buscar linguagens para {repo_full_name}: {e.response.status_code} - {e.response.text}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Erro de requisição ao buscar linguagens para {repo_full_name}: {e}")
    except Exception as e_json_lang:
        logger.error(f"Erro ao processar JSON de linguagens de {repo_full_name}: {e_json_lang}", exc_info=True)
    return None