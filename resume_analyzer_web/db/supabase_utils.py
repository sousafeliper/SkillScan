import logging
from ..config import supabase_client  # Importa o cliente Supabase do seu config

logger = logging.getLogger(__name__)

async def save_analysis_to_supabase_db(analysis_data: dict, user_id: str) -> int | None:
    """
    Salva o resultado de uma análise no banco de dados Supabase.

    Args:
        analysis_data: Um dicionário contendo os dados da análise.
        user_id: O ID do usuário logado que realizou a análise.

    Returns:
        O ID da análise inserida no banco, ou None em caso de erro.
    """
    if not analysis_data or not user_id:
        logger.error("Dados da análise ou user_id não fornecidos para salvar no Supabase.")
        return None

    try:
        # Adiciona o ID do usuário aos dados que serão inseridos
        analysis_data['user_id'] = user_id

        # Insere os dados na tabela 'analises' do Supabase
        # NOTA: Se sua tabela tiver um nome diferente, altere 'analises' abaixo.
        response = supabase_client.table('analises').insert(analysis_data).execute()

        # Verifica se a inserção foi bem-sucedida e retorna o ID
        if response.data:
            inserted_id = response.data[0].get('id')
            logger.info(f"Análise salva com sucesso no Supabase com o ID: {inserted_id}")
            return inserted_id
        else:
            logger.error(f"Falha ao salvar a análise no Supabase. Nenhuns dados retornados. Resposta: {response}")
            return None

    except Exception as e:
        logger.error(f"Exceção ao tentar salvar análise no Supabase: {e}", exc_info=True)
        return None