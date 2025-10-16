import google.generativeai as genai
import re
import asyncio
import logging
from ..config import GEMINI_API_KEY, SYSTEM_PROMPT_OVERALL_PROFILE_ANALYSIS

logger = logging.getLogger(__name__)


def construct_gemini_prompt_for_repo(repo_name: str, repo_description: str | None,
                                     readme_content: str | None, source_code_samples: dict | None,
                                     commit_activity: dict | None,  # Mantém o parâmetro
                                     user_prompt_template: str,
                                     username: str):  # Novo: username genérico
    repo_info_parts = [f"Nome do Repositório: {repo_name}"]
    repo_info_parts.append(f"Descrição: {repo_description if repo_description else 'Não fornecida.'}")

    if readme_content and not readme_content.startswith("ERRO_") and readme_content.strip():
        max_readme_length = 10000
        truncated_readme = readme_content[:max_readme_length]
        if len(readme_content) > max_readme_length:
            truncated_readme += "\n[... CONTEÚDO DO README TRUNCADO ...]"
        repo_info_parts.append(f"\nConteúdo do README (ou trecho):\n{truncated_readme}")
    elif readme_content and readme_content.startswith("ERRO_"):
        repo_info_parts.append(f"\nInformação do README: Falha ao buscar README ({readme_content}).")
    else:
        repo_info_parts.append("\nConteúdo do README: Não encontrado, vazio ou erro na busca.")

    if source_code_samples:
        repo_info_parts.append("\n\nAmostras de Código Fonte Coletadas (caminho: conteúdo):")
        for file_path, content in source_code_samples.items():
            repo_info_parts.append(
                f"\n\n--- Início do arquivo: {file_path} ---\n{content}\n--- Fim do arquivo: {file_path} ---")
    else:
        repo_info_parts.append("\n\nNenhuma amostra de código fonte foi coletada para este repositório.")

    # Generalizado para qualquer usuário
    if commit_activity and not commit_activity.get('error'):
        activity_text = f"\n\nAtividade de Commits do Usuário '{username}' neste Repositório:\n"
        activity_text += f"- Número de Commits: {commit_activity.get('commit_count', 'N/A')}\n"
        if commit_activity.get('first_commit_date') and commit_activity.get('last_commit_date'):
            activity_text += f"- Período de Atividade: de {commit_activity.get('first_commit_date')} a {commit_activity.get('last_commit_date')}\n"
        elif commit_activity.get('last_commit_date'):
            activity_text += f"- Último Commit: {commit_activity.get('last_commit_date')}\n"
        if commit_activity.get('commit_count', 0) == 0:
            activity_text += "- Nenhum commit encontrado para este usuário neste repositório.\n"
        repo_info_parts.append(activity_text)
    elif commit_activity and commit_activity.get('error'):
        repo_info_parts.append(
            f"\n\nNão foi possível buscar a atividade de commits do usuário: {commit_activity.get('error')}")

    repository_details_text = "\n".join(repo_info_parts)

    if "{repository_details}" not in user_prompt_template:
        logger.warning("Placeholder '{repository_details}' não encontrado no template, anexando ao final.")
        final_prompt = user_prompt_template + "\n\n" + repository_details_text
    else:
        final_prompt = user_prompt_template.replace("{repository_details}", repository_details_text)

    logger.debug(f"Prompt para Gemini (repo: {repo_name}) - Primeiros 1000 chars:\n{final_prompt[:1000]}...")
    if len(final_prompt) > 28000:
        logger.warning(f"Prompt para {repo_name} é longo ({len(final_prompt)} chars).")
    return final_prompt


async def evaluate_repository_with_gemini(repo_data: dict, user_prompt_template_for_gemini: str,
                                          commit_activity: dict | None, username: str):
    try:
        if not GEMINI_API_KEY:
            raise ValueError("Chave da API Gemini não configurada.")
        model_name = 'gemini-1.5-flash-latest'
        model = genai.GenerativeModel(model_name)

        prompt_text = construct_gemini_prompt_for_repo(
            repo_data.get('name', 'Nome Desconhecido'),
            repo_data.get('description'),
            repo_data.get('readme_content'),
            repo_data.get('source_code_samples'),
            commit_activity,
            user_prompt_template_for_gemini,
            username  # Passa o username genérico
        )

        generation_config = genai.types.GenerationConfig(temperature=0.2)
        response = await asyncio.to_thread(
            model.generate_content,
            contents=prompt_text,
            generation_config=generation_config,
            request_options={'timeout': 120}
        )
        full_text_response = response.text
        logger.info(f"Resposta completa do Gemini para {repo_data.get('name')} (início): {full_text_response[:600]}...")

        # Lógica de extração de score (mantida como está)
        score_from_gemini = 0.0
        primary_score_pattern = r"(?:SCORE|SCORE GERAL)(?:\s*\(0 a 10\))?:\s*([0-9]+\.?[0-9]*)"
        score_match = re.search(primary_score_pattern, full_text_response, re.IGNORECASE)

        if score_match:
            try:
                score_from_gemini = max(0.0, min(10.0, float(score_match.group(1))))
                logger.info(f"Score extraído para {repo_data.get('name')}: {score_from_gemini}")
            except (ValueError, IndexError):
                logger.warning(
                    f"Não foi possível converter score '{score_match.group(1)}' para {repo_data.get('name')}.")
        else:
            logger.warning(f"Padrão 'SCORE GERAL: X.X' não encontrado para {repo_data.get('name')}.")

        return {
            "score_from_gemini": score_from_gemini,
            "full_gemini_response_text": full_text_response
        }

    except Exception as e:
        logger.error(f"Erro ao avaliar {repo_data.get('name')} com Gemini: {e}", exc_info=True)
        return {"score_from_gemini": 0.0, "full_gemini_response_text": f"Exceção: {str(e)}"}


async def generate_overall_profile_analysis_with_gemini(
        analyzed_repositories_results: list,
        user_commit_activity_summary: list,
        candidate_name: str,
        profile_username: str,  # Generalizado
        platform: str):  # Novo: GitHub ou GitLab
    try:
        if not GEMINI_API_KEY:
            raise ValueError("Chave da API Gemini não configurada.")
        model_name = 'gemini-1.5-flash-latest'
        model = genai.GenerativeModel(model_name)

        repo_summary_parts = []
        for repo_eval in analyzed_repositories_results:
            repo_name = repo_eval.get('repo_name', 'N/A')
            repo_score = repo_eval.get('score', 'N/A')
            evaluation_notes = repo_eval.get('gemini_evaluation_notes', 'Nenhuma nota.')
            notes_snippet = ' '.join(evaluation_notes[:200].splitlines()) + (
                '...' if len(evaluation_notes) > 200 else '')
            repo_summary_parts.append(
                f"- Repositório: {repo_name}\n  Score Individual: {repo_score}\n  Resumo da Avaliação: {notes_snippet}"
            )
        repository_analysis_summary_text = "\n\n".join(repo_summary_parts)

        commit_activity_text_parts = []
        total_commits_in_analyzed_repos = 0
        if user_commit_activity_summary:
            for activity in user_commit_activity_summary:
                if activity and not activity.get('error') and activity.get('commit_count', 0) > 0:
                    total_commits_in_analyzed_repos += activity.get('commit_count', 0)
                    commit_activity_text_parts.append(
                        f"  - No repositório '{activity.get('repo_name', 'N/A')}': {activity.get('commit_count')} commits "
                        f"(de {activity.get('first_commit_date', 'N/A')} a {activity.get('last_commit_date', 'N/A')})."
                    )
            if not commit_activity_text_parts:
                commit_activity_text_parts.append("Nenhuma atividade de commit encontrada nos repositórios analisados.")
        else:
            commit_activity_text_parts.append("Não foi possível obter dados de atividade de commit.")

        commit_activity_summary_text = f"Total de commits (nos repositórios analisados): {total_commits_in_analyzed_repos}\nDetalhes por repositório:\n" + "\n".join(
            commit_activity_text_parts)

        # Prompt atualizado para ser genérico
        prompt_text = SYSTEM_PROMPT_OVERALL_PROFILE_ANALYSIS.format(
            candidate_name=candidate_name,
            # Inclui a plataforma para dar contexto à IA
            profile_info=f"Usuário {profile_username} no {platform}",
            commit_activity_summary_text=commit_activity_summary_text,
            repository_analysis_summary_text=repository_analysis_summary_text
        )
        # NOTA: Certifique-se que seu `SYSTEM_PROMPT_OVERALL_PROFILE_ANALYSIS` use `{profile_info}` em vez de `{github_username}`.

        logger.debug(f"Prompt para Análise Geral do Perfil (início): {prompt_text[:1000]}...")

        generation_config = genai.types.GenerationConfig(temperature=0.3)
        response = await asyncio.to_thread(
            model.generate_content, contents=prompt_text, generation_config=generation_config,
            request_options={'timeout': 180}
        )
        full_text_response = response.text
        logger.info(f"Resposta da Análise Geral do Perfil (início): {full_text_response[:600]}...")

        # Lógica de extração (mantida como está)
        overall_comment = "Não foi possível gerar o comentário geral do perfil."
        profile_score = 0.0
        comment_match = re.search(r"COMENTARIO_GERAL:\s*(.*)", full_text_response, re.DOTALL | re.IGNORECASE)
        score_match = re.search(r"NOTA_FINAL_PERFIL:\s*([0-9]+\.?[0-9]*)", full_text_response, re.IGNORECASE)

        if comment_match:
            overall_comment = comment_match.group(1).strip()
            if score_match and score_match.group(0) in overall_comment:
                overall_comment = overall_comment.replace(score_match.group(0), "").strip()
            logger.info("Comentário Geral do Perfil extraído.")
        else:
            logger.warning("Padrão 'COMENTARIO_GERAL:' não encontrado.")
            overall_comment = full_text_response  # Fallback

        if score_match:
            try:
                profile_score = max(0.0, min(10.0, float(score_match.group(1))))
                logger.info(f"Nota Final do Perfil extraída: {profile_score}")
            except (ValueError, IndexError):
                logger.warning(f"Não foi possível converter nota final '{score_match.group(1)}'.")
        else:
            logger.warning("Padrão 'NOTA_FINAL_PERFIL:' não encontrado.")

        return {"overall_comment": overall_comment, "profile_score": profile_score}

    except Exception as e:
        logger.error(f"Erro ao gerar análise geral do perfil com Gemini: {e}", exc_info=True)
        return {"overall_comment": f"Exceção: {str(e)}", "profile_score": 0.0}