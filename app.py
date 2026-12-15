# -*- coding: utf-8 -*-
"""Streamlit ID757: upload TXT/ZIP, run the unchanged reconciliation engine."""
import os
import sys
import time
import zipfile
import tempfile
import subprocess
from pathlib import Path
from datetime import date

import streamlit as st

st.set_page_config(page_title="Conciliação Intercompany ID757", page_icon="📊", layout="wide")
ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "conciliacao_id757.py"
CHUNK = 1024 * 1024
MAX_UNCOMPRESSED_MB = 1200  # per file, adjustable for authorized environments
MAX_RATIO = 250
TIMEOUT = 1800
LOG_TAIL = 30000


def size_text(n):
    return f"{n / (1024 ** 3):.2f} GB" if n >= 1024 ** 3 else f"{n / (1024 ** 2):.2f} MB"


def tail_log(path):
    if not path.exists():
        return "Log indisponível."
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - LOG_TAIL))
        return f.read().decode("utf-8", errors="replace")


def copy_limited(source, dest, limit_bytes):
    total = 0
    with dest.open("wb") as out:
        while True:
            block = source.read(CHUNK)
            if not block:
                break
            total += len(block)
            if total > limit_bytes:
                raise ValueError(f"Arquivo descompactado excede {size_text(limit_bytes)}.")
            out.write(block)
    return total


def prepare_upload(upload, dest, label):
    """Extract one TXT from a ZIP, or copy TXT, without getvalue()."""
    limit = MAX_UNCOMPRESSED_MB * 1024 * 1024
    upload.seek(0)
    try:
        if upload.name.lower().endswith(".zip"):
            with zipfile.ZipFile(upload) as archive:
                candidates = [i for i in archive.infolist()
                              if not i.is_dir() and i.filename.lower().endswith(".txt")
                              and not Path(i.filename).name.startswith("__MACOSX")]
                if len(candidates) != 1:
                    raise ValueError(f"{label}: ZIP deve conter exatamente um TXT (encontrados: {len(candidates)}).")
                info = candidates[0]
                if info.flag_bits & 0x1:
                    raise ValueError(f"{label}: ZIP protegido por senha não é aceito.")
                if info.file_size > limit:
                    raise ValueError(f"{label}: TXT excede {MAX_UNCOMPRESSED_MB} MB após descompactar.")
                if info.file_size > MAX_RATIO * max(1, info.compress_size):
                    raise ValueError(f"{label}: taxa de compactação incomum; arquivo recusado por segurança.")
                with archive.open(info) as source:
                    n = copy_limited(source, dest, limit)
                return f"{label}: ZIP extraído ({size_text(n)} de TXT)."
        elif upload.name.lower().endswith(".txt"):
            n = copy_limited(upload, dest, limit)
            return f"{label}: TXT recebido ({size_text(n)})."
        else:
            raise ValueError(f"{label}: envie .txt ou .zip.")
    except (zipfile.BadZipFile, EOFError) as exc:
        raise ValueError(f"{label}: ZIP inválido ou incompleto.") from exc
    finally:
        upload.seek(0)


def clear_previous():
    folder = st.session_state.get("workdir")
    if folder is not None:
        folder.cleanup()
    for key in ("workdir", "result_path", "result_name", "log", "duration"):
        st.session_state[key] = None


def run_engine(ap, ar, analysis_date):
    clear_previous()
    tmp = tempfile.TemporaryDirectory(prefix="id757_")
    st.session_state.workdir = tmp
    folder = Path(tmp.name)
    ap_path, ar_path = folder / "FBL1H.txt", folder / "FBL5H.txt"
    output_base, log_path = folder / "Conciliacao_ID757", folder / "processamento.log"

    st.info(prepare_upload(ap, ap_path, "FBL1H / AP"))
    st.info(prepare_upload(ar, ar_path, "FBL5H / AR"))
    command = [sys.executable, "-u", str(ENGINE),
               "--ap", str(ap_path), "--ar", str(ar_path),
               "--data", analysis_date.strftime("%d/%m/%Y"),
               "--saida", str(output_base)]
    started = time.monotonic()
    with log_path.open("wb") as logfile:
        process = subprocess.run(command, stdout=logfile, stderr=subprocess.STDOUT,
                                 cwd=str(ROOT), timeout=TIMEOUT, check=False)
    st.session_state.log = tail_log(log_path)
    if process.returncode != 0:
        raise RuntimeError(f"Motor ID757 terminou com código {process.returncode}.\n\n{st.session_state.log}")
    result = Path(str(output_base) + ".txt")
    if not result.is_file() or result.stat().st_size == 0:
        raise RuntimeError("TXT final ausente ou vazio.\n\n" + st.session_state.log)
    st.session_state.result_path = str(result)
    st.session_state.result_name = f"Conciliacao_ID757_{analysis_date:%Y%m%d}.txt"
    st.session_state.duration = time.monotonic() - started


for key in ("workdir", "result_path", "result_name", "log", "duration"):
    if key not in st.session_state:
        st.session_state[key] = None

st.title("Conciliação Intercompany | ID757")
st.write("Envie **FBL1H** e **FBL5H** em TXT ou ZIP (um TXT por ZIP). As regras do motor original são preservadas.")
st.warning("Em hospedagem pública, use apenas arquivos fictícios ou dados cuja utilização tenha sido autorizada.")
st.subheader("1. Arquivos SAP")
left, right = st.columns(2)
with left:
    ap = st.file_uploader("FBL1H | AP", type=["txt", "zip"], key="ap")
    if ap:
        st.caption(f"{ap.name} | {size_text(ap.size)} compactado/original")
with right:
    ar = st.file_uploader("FBL5H | AR", type=["txt", "zip"], key="ar")
    if ar:
        st.caption(f"{ar.name} | {size_text(ar.size)} compactado/original")
st.subheader("2. Data-base")
analysis_date = st.date_input("Data da análise", value=date.today(), format="DD/MM/YYYY")
st.caption("Classificação FNE: limite de 30 dias, conforme conciliacao_id757.py.")
st.subheader("3. Processamento")
st.markdown("""
**O aplicativo executará automaticamente:**

- Leitura dos arquivos FBL1H (AP) e FBL5H (AR), em TXT ou ZIP.
- Padronização das notas fiscais e agrupamento por NF.
- Soma dos valores em moeda da empresa (`CURRVAL_10`) em cada lado.
- Relacionamento AP x AR e cálculo da diferença: **AP + AR**.
- Classificação do resultado pelas regras ID757 e geração do TXT final.
""")
# Destaca o título do painel de regras sem alterar seu conteúdo.
st.markdown("""
<style>
div[data-testid="stExpander"] details summary {
    background-color: #eaf2ff;
    border-left: 5px solid #1565c0;
    border-radius: 6px;
    padding: 14px 16px;
}
div[data-testid="stExpander"] details summary p {
    font-size: 19px !important;
    font-weight: 800 !important;
    color: #123d70 !important;
}
@media (prefers-color-scheme: dark) {
    div[data-testid="stExpander"] details summary { background-color: #18304b; }
    div[data-testid="stExpander"] details summary p { color: #e1efff !important; }
}
</style>
""", unsafe_allow_html=True)
with st.expander("📋 VER REGRAS DE CLASSIFICAÇÃO ID757", expanded=True):
    st.markdown("""
**1. Existe AR, mas o saldo AP é zero**

- Documento AR do tipo **RV** com mais de **30 dias** entre a data-base e a data de lançamento AR: **FNE | Meses anteriores |**.
- Documento AR do tipo **RV** com até **30 dias**: **FNE | Mes Corrente |**.
- Documento AR de outro tipo: **Backlog de carteira**.

**2. Saldo AP igual a zero e saldo AR igual a zero**

- **NF Estornada**.

**3. Existe AP, mas o saldo AR é zero**

- NF AP identificada como **Backlog Carteira AP**: **Backlog de carteira**.
- Saldo AP **positivo**: **Devolução em aberto**.
- Saldo AP **negativo**: **Contas a pagar em aberto**.

**4. Existem saldos AP e AR**

- Diferença absoluta **menor que 0,01**: **Aguardando recebimento | Pagamento**.
- Nos demais casos: **Diferença de Preço**.

**Critérios de cálculo:** os totais por NF são arredondados para **1 casa decimal** e a diferença AP + AR é arredondada para **0 casas decimais**, conforme o motor atual. As condições são avaliadas na ordem acima. O prazo de 30 dias é contado a partir da data-base selecionada, não pelo mês-calendário.
""")
if st.button("Executar conciliação", type="primary", use_container_width=True):
    if not ap or not ar:
        st.error("Envie os dois arquivos TXT ou ZIP.")
    elif not ENGINE.is_file():
        st.error("Arquivo conciliacao_id757.py não encontrado ao lado de app.py.")
    else:
        with st.spinner("Extraindo arquivos e processando a conciliação..."):
            try:
                run_engine(ap, ar, analysis_date)
            except subprocess.TimeoutExpired:
                st.error("Processamento excedeu 30 minutos.")
            except Exception as exc:
                st.error("Falha ao preparar ou processar os arquivos.")
                st.code(str(exc)[-LOG_TAIL:], language="text")

result_path = st.session_state.result_path
if result_path and Path(result_path).is_file():
    st.divider()
    st.subheader("4. Resultado")
    st.success("Conciliação concluída.")
    st.metric("Tamanho do TXT", size_text(Path(result_path).stat().st_size))
    st.caption(f"Tempo de processamento: {st.session_state.duration:.1f} segundos")
    # Streamlit may still buffer the download in RAM. This is a hosting limitation.
    with open(result_path, "rb") as result_file:
        st.download_button("Baixar conciliação TXT", data=result_file,
                           file_name=st.session_state.result_name,
                           mime="text/plain", type="primary", use_container_width=True,
                           on_click="ignore")
    with st.expander("Log do processamento"):
        st.code(st.session_state.log or "Sem mensagens.", language="text")

st.divider()
st.caption("ID757 | SAP FBL1H x FBL5H | TXT ou ZIP")
