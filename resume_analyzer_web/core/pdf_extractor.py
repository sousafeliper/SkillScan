# resume_analyzer_web/core/pdf_extractor.py
import fitz  # PyMuPDF
import re
import logging
import io

logger = logging.getLogger(__name__)


def extract_github_link_from_pdf(pdf_file_stream) -> str | None:
    """
    Extrai o primeiro link do GitHub encontrado em um stream de arquivo PDF.
    O stream de entrada deve ser um objeto de arquivo aberto em modo binário (ex: BytesIO ou resultado de open(..., 'rb')).
    """
    doc = None  # Inicializa doc para garantir que doc.close() não falhe se a abertura falhar
    try:
        # Garante que o stream está no início, caso já tenha sido lido parcialmente
        if hasattr(pdf_file_stream, 'seek') and callable(pdf_file_stream.seek):
            pdf_file_stream.seek(0)

        # Lê o conteúdo do stream para um objeto bytes
        # PyMuPDF espera bytes para o parâmetro 'stream'
        pdf_bytes = pdf_file_stream.read()

        # Verifica se pdf_bytes é de fato bytes, caso o stream esteja vazio ou seja inválido
        if not isinstance(pdf_bytes, bytes):
            logger.error(f"Conteúdo do stream não é bytes. Tipo recebido: {type(pdf_bytes)}. O stream pode estar vazio ou incorreto.")
            return None
        if not pdf_bytes:
            logger.error("Stream de PDF está vazio.")
            return None

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        github_links = []
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            text = page.get_text("text")
            # Expressão regular aprimorada para evitar captura excessiva e incluir repositórios com pontos/hífens
            found_on_page = re.findall(r'https?://(?:www\.)?github\.com/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_.-]+)*\/?', text)
            if found_on_page:
                # Remove a barra final dos links para consistência, se houver
                github_links.extend([link.rstrip('/') for link in found_on_page])


        if not github_links:
            logger.info("Nenhum link do GitHub encontrado no PDF.")
            return None

        # Filtra para garantir que são links únicos
        unique_github_links = sorted(list(set(github_links)), key=github_links.index)

        for link in unique_github_links:
            # Prioriza links de perfil (github.com/username)
            # Remove a barra final para a correspondência do regex
            if re.match(r'https?://(?:www\.)?github\.com/[a-zA-Z0-9_-]+$', link):
                logger.info(f"Link de perfil priorizado encontrado no PDF: {link}")
                return link

        # Se nenhum link de perfil direto for encontrado, retorna o primeiro link genérico do GitHub
        logger.info(f"Retornando o primeiro link genérico do GitHub encontrado no PDF: {unique_github_links[0]}")
        return unique_github_links[0]

    except fitz.EmptyFileError:
        logger.error("Erro ao processar PDF: Arquivo PDF está vazio ou corrompido (EmptyFileError).")
        return None
    except fitz.FileDataError as e:
        logger.error(f"Erro ao processar PDF: Problema com os dados do arquivo PDF (FileDataError): {e}", exc_info=True)
        return None
    except Exception as e:
        logger.error(f"Erro inesperado ao processar PDF para extrair link do GitHub: {e}", exc_info=True)
        return None
    finally:
        if doc:
            doc.close()
