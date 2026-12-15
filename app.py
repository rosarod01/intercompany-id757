# -*- coding: utf-8 -*-

import sys
import subprocess
import tempfile
from pathlib import Path
from datetime import date

import streamlit as st


# ============================================================
# CONFIGURAÇÕES
# ============================================================

st.set_page_config(
    page_title="Conciliação Intercompany ID757",
    page_icon="📊",
    layout="wide"
)

PASTA_APP = Path(__file__).resolve().parent

SCRIPT_PROCESSAMENTO = (
    PASTA_APP / "conciliacao_id757.py"
)


# ============================================================
# ESTILO DA INTERFACE
# ============================================================

st.markdown(
    """
    <style>

    .block-container {
        padding-top: 2rem;
        max-width: 1100px;
    }

    h1 {
        color: #1565C0;
    }

    div.stButton > button {
        width: 100%;
        border-radius: 8px;
        font-weight: bold;
    }

    </style>
    """,
    unsafe_allow_html=True
)


# ============================================================
# CABEÇALHO
# ============================================================

st.title("Conciliação Intercompany | ID757")

st.markdown(
    """
    **Automação de Conciliação AP x AR**

    Importe os relatórios SAP FBL1H e FBL5H,
    selecione a data-base e execute a análise automaticamente.
    """
)

st.divider()


# ============================================================
# UPLOAD DOS ARQUIVOS
# ============================================================

st.subheader("1. Importação dos arquivos SAP")

col1, col2 = st.columns(2)

with col1:

    arquivo_ap = st.file_uploader(
        "FBL1H | Contas a Pagar (AP)",
        type=["txt"],
        key="upload_ap"
    )

    if arquivo_ap is not None:

        st.success(
            f"Arquivo carregado: {arquivo_ap.name}"
        )

        st.caption(
            f"Tamanho: "
            f"{arquivo_ap.size / 1024 / 1024:.2f} MB"
        )


with col2:

    arquivo_ar = st.file_uploader(
        "FBL5H | Contas a Receber (AR)",
        type=["txt"],
        key="upload_ar"
    )

    if arquivo_ar is not None:

        st.success(
            f"Arquivo carregado: {arquivo_ar.name}"
        )

        st.caption(
            f"Tamanho: "
            f"{arquivo_ar.size / 1024 / 1024:.2f} MB"
        )


st.divider()


# ============================================================
# DATA DE ANÁLISE
# ============================================================

st.subheader("2. Data-base da conciliação")

data_analise = st.date_input(
    "Selecione a data de análise",
    value=date.today(),
    format="DD/MM/YYYY"
)

st.info(
    "A data será utilizada nas regras de classificação "
    "FNE, considerando o limite de 30 dias."
)

st.divider()


# ============================================================
# INFORMAÇÕES DO PROCESSAMENTO
# ============================================================

st.subheader("3. Executar processamento")

st.markdown(
    """
    **O aplicativo executará automaticamente:**

    - Leitura dos arquivos FBL1H e FBL5H.
    - Tratamento dos números das notas fiscais.
    - Agrupamento dos documentos AP e AR.
    - Soma dos valores em moeda da empresa.
    - Relacionamento entre as duas bases.
    - Cálculo das diferenças.
    - Aplicação das regras de conciliação.
    - Geração do arquivo TXT final.
    """
)


# ============================================================
# CONTROLE DE RESULTADOS
# ============================================================

if "resultado_txt" not in st.session_state:
    st.session_state.resultado_txt = None

if "nome_resultado" not in st.session_state:
    st.session_state.nome_resultado = None

if "log_processamento" not in st.session_state:
    st.session_state.log_processamento = None


# ============================================================
# BOTÃO PROCESSAR
# ============================================================

processar = st.button(
    "Executar conciliação",
    type="primary",
    use_container_width=True
)


if processar:

    # Limpa resultados anteriores
    st.session_state.resultado_txt = None
    st.session_state.nome_resultado = None
    st.session_state.log_processamento = None

    # Valida os arquivos
    if arquivo_ap is None or arquivo_ar is None:

        st.error(
            "É necessário importar os dois arquivos SAP."
        )

        st.stop()

    # Valida o script de processamento
    if not SCRIPT_PROCESSAMENTO.exists():

        st.error(
            "O arquivo conciliacao_id757.py "
            "não foi encontrado na pasta do aplicativo."
        )

        st.stop()

    # ========================================================
    # EXECUÇÃO
    # ========================================================

    with st.spinner(
        "Processando conciliação. Aguarde..."
    ):

        try:

            # Cria pasta temporária exclusiva
            with tempfile.TemporaryDirectory() as pasta_temp:

                pasta_temp = Path(pasta_temp)

                # Arquivos temporários
                caminho_ap = (
                    pasta_temp / "FBL1H.txt"
                )

                caminho_ar = (
                    pasta_temp / "FBL5H.txt"
                )

                caminho_saida = (
                    pasta_temp / "Conciliacao_ID757"
                )

                # Salva os arquivos enviados
                caminho_ap.write_bytes(
                    arquivo_ap.getvalue()
                )

                caminho_ar.write_bytes(
                    arquivo_ar.getvalue()
                )

                # Formata a data
                data_formatada = (
                    data_analise.strftime("%d/%m/%Y")
                )

                # Comando que executa o código original
                comando = [
                    sys.executable,
                    str(SCRIPT_PROCESSAMENTO),

                    "--ap",
                    str(caminho_ap),

                    "--ar",
                    str(caminho_ar),

                    "--data",
                    data_formatada,

                    "--saida",
                    str(caminho_saida)
                ]

                # Executa o Python original
                processo = subprocess.run(
                    comando,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=1800
                )

                # Captura o log
                log_completo = (
                    processo.stdout
                    + "\n"
                    + processo.stderr
                )

                st.session_state.log_processamento = (
                    log_completo
                )

                # Verifica se ocorreu erro
                if processo.returncode != 0:

                    st.error(
                        "O processamento apresentou um erro."
                    )

                    st.code(
                        log_completo,
                        language="text"
                    )

                    st.stop()

                # Arquivo TXT esperado
                arquivo_resultado = Path(
                    str(caminho_saida) + ".txt"
                )

                if not arquivo_resultado.exists():

                    st.error(
                        "O processamento terminou, mas "
                        "o arquivo TXT não foi encontrado."
                    )

                    st.code(
                        log_completo,
                        language="text"
                    )

                    st.stop()

                # Lê o resultado final
                resultado_bytes = (
                    arquivo_resultado.read_bytes()
                )

                # Define o nome para download
                nome_final = (
                    "Conciliacao_ID757_"
                    + data_analise.strftime("%Y%m%d")
                    + ".txt"
                )

                # Armazena o resultado
                st.session_state.resultado_txt = (
                    resultado_bytes
                )

                st.session_state.nome_resultado = (
                    nome_final
                )

        except subprocess.TimeoutExpired:

            st.error(
                "O processamento ultrapassou "
                "o limite de 30 minutos."
            )

        except Exception as erro:

            st.error(
                f"Erro durante o processamento: {erro}"
            )


# ============================================================
# RESULTADO
# ============================================================

if st.session_state.resultado_txt is not None:

    st.divider()

    st.subheader("4. Resultado da conciliação")

    st.success(
        "Conciliação processada com sucesso!"
    )

    tamanho_mb = (
        len(st.session_state.resultado_txt)
        / 1024
        / 1024
    )

    st.metric(
        "Tamanho do arquivo gerado",
        f"{tamanho_mb:.2f} MB"
    )

    # Botão para baixar o TXT
    st.download_button(
        label="Baixar conciliação TXT",
        data=st.session_state.resultado_txt,
        file_name=st.session_state.nome_resultado,
        mime="text/plain",
        type="primary",
        use_container_width=True
    )

    # Log opcional
    with st.expander(
        "Visualizar log do processamento"
    ):

        st.code(
            st.session_state.log_processamento,
            language="text"
        )


# ============================================================
# RODAPÉ
# ============================================================

st.divider()

st.caption(
    "Conciliação Intercompany ID757 | "
    "SAP FBL1H x FBL5H"
)