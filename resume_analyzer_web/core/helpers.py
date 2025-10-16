# resume_analyzer_web/core/helpers.py
import re
import logging

logger = logging.getLogger(__name__)


def get_username_from_link(github_link: str | None):
    """Extrai o nome de usuário de um link de perfil ou repositório do GitHub."""
    if not github_link:
        return None

    # Remove "www." e "/" no final para normalizar
    normalized_link = github_link.replace("www.", "").rstrip('/')

    # Tenta extrair de um link de perfil (e.g., github.com/username)
    match_profile = re.search(r'github\.com/([a-zA-Z0-9_-]+)$', normalized_link)
    if match_profile:
        username = match_profile.group(1)
        logger.debug(f"Nome de usuário '{username}' extraído de link de perfil: {github_link}")
        return username

    # Tenta extrair de um link de repositório (e.g., github.com/username/repo)
    match_repo = re.search(r'github\.com/([a-zA-Z0-9_-]+)/[a-zA-Z0-9_.-]+', normalized_link)
    if match_repo:
        username = match_repo.group(1)
        logger.debug(f"Nome de usuário '{username}' extraído de link de repositório: {github_link}")
        return username

    logger.warning(f"Não foi possível extrair nome de usuário do link: {github_link}")
    return None


def sanitize_filename(filename: str) -> str:
    """Remove caracteres problemáticos de um nome de arquivo."""
    # Remove caracteres inválidos para nomes de arquivo na maioria dos sistemas
    # Mantém letras, números, underscores, hífens e pontos.
    sanitized = re.sub(r'[^\w\.\-]', '_', filename)
    # Evita nomes de arquivo excessivamente longos
    return sanitized[:200]