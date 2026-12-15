# -*- coding: utf-8 -*-
"""Interface Streamlit para o motor de conciliacao ID757 (sem alterar suas regras)."""
import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from datetime import date

import streamlit as st

st.set_page_config(page_title="Conciliação Intercompany ID757", page_icon="📊", layout="wide")
PASTA_APP = Path(__file__).resolve().parent
SCRIPT_PROCESSAMENTO = PASTA_APP / "conciliacao_id757.py"
BLOCO = 1024 * 1024
TIMEOUT = 1800
LOG_LIMITE = 30000


def tamanho_legivel(n):
    mb = n / (1024 ** 2)
    return f"{mb / 1024:.2f} GB" if mb >= 1024 else f"{mb:.2f} MB"


def copiar_upload(upload, destino):
    upload.seek(0)
    with open(destino, "wb") as saida:
        while True:
            bloco = upload.read(BLOCO)
            if not bloco:
                break
            saida.write(bloco)
    upload.seek(0)


def ultimas_linhas_log(caminho):
    if not caminho.exists():
        return "Nenhum log disponível."
    with open(caminho, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - LOG_LIMITE))
        return f.read().decode("utf-8", errors="replace")


def limpar_anterior():
    antigo = st.session_state.get("diretorio_execucao")
    if antigo is not None:
        try:
            antigo.cleanup()
        except OSError:
            pass
    for chave in ("diretorio_execucao", "resultado", "nome_resultado", "log", "segundos"):
        st.session_state[chave] = None


def executar(ap, ar, data_base):
    limpar_anterior()
    diretorio = tempfile.TemporaryDirectory(prefix="id757_")
    st.session_state.diretorio_execucao = diretorio
    pasta = Path(diretorio.name)
    arquivo_ap = pasta / "FBL1H.txt"
    arquivo_ar = pasta / "FBL5H.txt"
    prefixo_saida = pasta / "Conciliacao_ID757"
    log_path = pasta / "processamento.log"
    copiar_upload(ap, arquivo_ap)
    copiar_upload(ar, arquivo_ar)
    comando = [sys.executable, "-u", str(SCRIPT_PROCESSAMENTO),
               "--ap", str(arquivo_ap), "--ar", str(arquivo_ar),
               "--data", data_base.strftime("%d/%m/%Y"),
               "--saida", str(prefixo_saida)]
    inicio = time.monotonic()
    with open(log_path, "wb") as log_file:
        processo = subprocess.run(comando, stdout=log_file, stderr=subprocess.STDOUT,
                                  cwd=str(PASTA_APP), timeout=TIMEOUT, check=False)
    st.session_state.log = ultimas_linhas_log(log_path)
    if processo.returncode != 0:
        raise RuntimeError(f"Processamento terminou com código {processo.returncode}.\n\n{st.session_state.log}")
    resultado = Path(str(prefixo_saida) + ".txt")
    if not resultado.is_file() or resultado.stat().st_size == 0:
        raise RuntimeError("O motor não gerou um TXT válido.\n\n" + st.session_state.log)
    st.session_state.resultado = str(resultado)
    st.session_state.nome_resultado = f"Conciliacao_ID757_{data_base:%Y%m%d}.txt"
    st.session_state.segundos = time.monotonic() - inicio


for chave in ("diretorio_execucao", "resultado", "nome_resultado", "log", "segundos"):
    if chave not in st.session_state:
        st.session_state[chave] = None

st.title("Conciliação Intercompany | ID757")
st.write("Envie os relatórios SAP FBL1H e FBL5H, escolha a data-base e baixe o TXT consolidado.")
st.divider()
st.subheader("1. Importação dos arquivos SAP")
c1, c2 = st.columns(2)
with c1:
    ap = st.file_uploader("FBL1H | Contas a Pagar (AP)", type=["txt"], key="ap")
    if ap:
        st.success(f"{ap.name} | {tamanho_legivel(ap.size)}")
with c2:
    ar = st.file_uploader("FBL5H | Contas a Receber (AR)", type=["txt"], key="ar")
    if ar:
        st.success(f"{ar.name} | {tamanho_legivel(ar.size)}")
st.divider()
st.subheader("2. Data-base da conciliação")
data_base = st.date_input("Data da análise", value=date.today(), format="DD/MM/YYYY")
st.caption("As regras de FNE usam 30 dias, conforme o motor ID757 original.")
st.divider()
st.subheader("3. Executar processamento")
st.write("O motor original faz leitura, padronização das NFs, agrupamento, conciliação e classificação.")
if st.button("Executar conciliação", type="primary", use_container_width=True):
    if ap is None or ar is None:
        st.error("Selecione os dois arquivos TXT.")
    elif not SCRIPT_PROCESSAMENTO.is_file():
        st.error("Não encontrei conciliacao_id757.py na mesma pasta do app.py.")
    else:
        with st.spinner("Processando conciliação. Aguarde..."):
            try:
                executar(ap, ar, data_base)
            except subprocess.TimeoutExpired:
                st.error("O processamento excedeu 30 minutos.")
            except Exception as exc:
                st.error("Falha no processamento.")
                st.code(str(exc)[-LOG_LIMITE:], language="text")

caminho = st.session_state.resultado
if caminho and Path(caminho).is_file():
    st.divider()
    st.subheader("4. Resultado da conciliação")
    st.success("Conciliação processada com sucesso!")
    st.metric("Tamanho do TXT", tamanho_legivel(Path(caminho).stat().st_size))
    if st.session_state.segundos is not None:
        st.caption(f"Tempo de execução: {st.session_state.segundos:.1f} segundos")
    # O Streamlit pode manter o download em RAM internamente, mesmo com arquivo em disco.
    with open(caminho, "rb") as f:
        st.download_button("Baixar conciliação TXT", data=f,
                           file_name=st.session_state.nome_resultado,
                           mime="text/plain", type="primary",
                           use_container_width=True, on_click="ignore")
    with st.expander("Visualizar log do processamento"):
        st.code(st.session_state.log or "Nenhum log disponível.", language="text")

st.divider()
st.caption("Conciliação Intercompany ID757 | SAP FBL1H x FBL5H")
