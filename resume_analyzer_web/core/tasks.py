# resume_analyzer_web/tasks.py
import asyncio
import logging
import json
import re
from datetime import datetime, timezone
from ..config import supabase_client
from .helpers import get_username_from_link
from .github_collector import (
    get_repo_readme_content,
    get_repo_source_code_samples,
    get_repo_languages
)
from .gemini_analyzer import evaluate_repository_with_gemini


logger = logging.getLogger(__name__)


def get_repo_full_name_from_url(url):
    """Extrai 'usuario/repositorio' de uma URL do GitHub."""
    if not url: return None
    match = re.search(r"github\.com/([^/]+/[^/]+)", url)
    return match.group(1).replace('.git', '') if match else None


async def save_analysis_to_supabase_db(candidate_data_to_save: dict, user_id: str):
    """Salva o resultado de uma análise no banco e o vincula a um funcionário, se aplicável."""
    if not supabase_client: return None
    candidate_data_to_save['user_id'] = user_id
    candidate_data_to_save['data_analise'] = datetime.now(timezone.utc).isoformat()
    if 'linguagens' not in candidate_data_to_save:
        candidate_data_to_save['linguagens'] = []

    analysis_id = None
    try:
        response = await asyncio.to_thread(
            lambda: supabase_client.table('analises').insert(candidate_data_to_save).execute()
        )
        if response.data:
            analysis_id = response.data[0]['id']
            logger.info(f"Análise para '{candidate_data_to_save.get('nome')}' salva com ID: {analysis_id}")

            func_response = await asyncio.to_thread(
                lambda: supabase_client.table('funcionarios').select('id').eq('profile_url',
                                                                              candidate_data_to_save['profile_url']).eq(
                    'user_id', user_id).execute()
            )
            if func_response.data:
                funcionario_id = func_response.data[0]['id']
                await asyncio.to_thread(
                    lambda: supabase_client.table('funcionarios').update({'last_analysis_id': analysis_id}).eq('id',
                                                                                                               funcionario_id).execute()
                )
    except Exception as e:
        logger.error(f"Exceção ao salvar no Supabase: {e}", exc_info=True)
    return analysis_id


async def processar_avaliacao_tecnica_task(desafio_id, user_id, form_data):
    """
    Função principal que executa todo o fluxo de uma avaliação técnica.
    """
    nome_candidato = form_data.get('nome_candidato')
    repo_url = form_data.get('repo_url')
    proposta = form_data.get('proposta')

    repo_full_name = get_repo_full_name_from_url(repo_url)

    if not all([repo_full_name, nome_candidato, proposta]):
        logger.error("Dados insuficientes do formulário para processar submissão.")
        raise ValueError("Dados insuficientes do formulário.")


    try:
        username = repo_full_name.split('/')[0]
    except (AttributeError, IndexError):
        logger.error(f"Não foi possível extrair o username de '{repo_full_name}'")
        raise ValueError("URL de repositório inválida.")

    prompt_template = """Você é um líder técnico sênior avaliando a entrega de um desafio.

**PROPOSTA DO DESAFIO:**
{proposta_do_desafio}

**DADOS DO REPOSITÓRIO ENVIADO (CÓDIGO E README):**
{dados_do_repositorio}

Com base na proposta e no código enviado, faça uma AVALIAÇÃO TÉCNICA OBJETIVA. Sua resposta deve seguir estritamente o formato abaixo:

SCORE GERAL (0 a 10): [Sua pontuação de 0.0 a 10.0 para a entrega, baseado no cumprimento da proposta e na qualidade do código]

PONTOS FORTES:
- [Ponto forte 1, ex: Cumpriu o requisito X da proposta com código limpo e eficiente.]
- [Ponto forte 2, ex: A estrutura do projeto está bem organizada e fácil de entender.]
- [Ponto forte 3, ex: Bom uso da biblioteca Y para resolver o problema Z.]

PONTOS DE MELHORIA:
- [Ponto de melhoria 1, ex: O requisito W não foi totalmente atendido ou apresenta bugs.]
- [Ponto de melhoria 2, ex: Faltou tratamento de erros no arquivo A, o que pode causar falhas.]
- [Ponto de melhoria 3, ex: A documentação no README poderia ser mais detalhada.]

CONCLUSÃO:
[Um parágrafo final resumindo se o desafio foi cumprido, o nível técnico da entrega (Júnior, Pleno, Sênior) e a sua recomendação.]"""



    submissao_resp = await asyncio.to_thread(
        lambda: supabase_client.table('submissoes').insert({
            'desafio_id': desafio_id, 'nome_candidato': nome_candidato,
            'repo_url': repo_url, 'user_id': user_id
        }).execute()
    )
    submissao_id = submissao_resp.data[0]['id']

    logger.info(f"Iniciando Avaliação Técnica para: {repo_full_name}")

    readme, languages, code_samples = await asyncio.gather(
        asyncio.to_thread(get_repo_readme_content, repo_full_name),
        asyncio.to_thread(get_repo_languages, repo_full_name),
        asyncio.to_thread(get_repo_source_code_samples, repo_full_name, None, 5)
    )

    dados_repo_texto = f"### CONTEÚDO DO README:\n{readme or 'Nenhum README encontrado.'}\n\n### AMOSTRAS DE CÓDIGO COLETADAS:\n{json.dumps(code_samples, indent=2, ensure_ascii=False)}"
    final_prompt = prompt_template.format(
        proposta_do_desafio=proposta,
        dados_do_repositorio=dados_repo_texto
    )


    evaluation_result = await evaluate_repository_with_gemini(
        {"name": repo_full_name},
        final_prompt,
        None,
        username  # <-- Argumento adicionado
    )

    analysis_data_to_save = {
        "nome": nome_candidato, "profile_url": repo_url,
        "nota_qualidade": evaluation_result.get('score_from_gemini', 0),
        "comentario_ia": evaluation_result.get('full_gemini_response_text', "Não foi possível gerar a avaliação."),
        "repos_analisados": 1,
        "linguagens": list(languages.keys()) if languages else []
    }
    analysis_id = await save_analysis_to_supabase_db(analysis_data_to_save, user_id)

    if analysis_id:
        await asyncio.to_thread(
            lambda: supabase_client.table('submissoes').update({'analysis_id': analysis_id}).eq('id',
                                                                                                submissao_id).execute()
        )
