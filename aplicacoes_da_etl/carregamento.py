from pathlib import Path
import sqlite3
from transformacao import reconciliar

atrasos, a_receber, a_pagar = reconciliar

tabelas = {
    "atrasos": atrasos,
    "a_receber": a_receber,
    "a_pagar": a_pagar,
}

# Tornando os montantes compatíveis com o Power BI:
tabelas["atrasos"]['inteiro'] = tabelas["atrasos"]['liquido_esperado'].astype('int')
tabelas["atrasos"]['decimal'] = (100 * (tabelas["atrasos"]['liquido_esperado'] - tabelas["atrasos"]['inteiro'])).astype('int')
tabelas["atrasos"]['liquido_esperado'] = tabelas["atrasos"]['inteiro'].astype('str') + ',' + tabelas["atrasos"]['decimal'].astype('str')

tabelas["a_receber"]['inteiro'] = tabelas["a_receber"]['a_receber'].astype('int')
tabelas["a_receber"]['decimal'] = (100 * (tabelas["a_receber"]['a_receber'] - tabelas["a_receber"]['inteiro'])).astype('int')
tabelas["a_receber"]['a_receber'] = tabelas["a_receber"]['inteiro'].astype('str') + ',' + tabelas["a_receber"]['decimal'].astype('str')

tabelas["a_pagar"]['inteiro'] = tabelas["a_pagar"]['a_pagar'].astype('int')
tabelas["a_pagar"]['decimal'] = (100 * (tabelas["a_pagar"]['a_pagar'] - tabelas["a_pagar"]['inteiro'])).astype('int')
tabelas["a_pagar"]['a_pagar'] = tabelas["a_pagar"]['inteiro'].astype('str') + ',' + tabelas["a_pagar"]['decimal'].astype('str')

db_path = Path(__file__).resolve().parent / "banco.db"

with sqlite3.connect(db_path) as conn:
    for nome_tabela, df in tabelas.items():
        df.to_sql(nome_tabela, conn, if_exists="replace", index=False)
        print(f'Tabela {nome_tabela} Salva com sucesso no banco.db do SQlite3')