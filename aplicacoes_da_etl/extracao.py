import pandas as pd
import sqlite3

from pathlib import Path
import sqlite3
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "banco.db"

# Carregando do banco de dados sqlite3:

def carregar(datasets):
    '''
    Essa função recebe um dicionário com informações de um conjunto de datasets salvos no 'banco.db' do SQLite3, 
    onde os seus elementos 'chave': valor são dados da seguinte forma:
    'dataset_name': [
                'query',
                ['colunas_categoricas'], 
                ['colunas_datetime']
                 ]

    E retorna a quintupla de dataframes (gateway, taxas, prazos, adquirentes, estabelecimentos)
    '''

    with sqlite3.connect(DB_PATH) as conn:
        gateway = pd.read_sql_query(datasets['transacoes_do_gateway'][0], conn, dtype={col: 'category' for col in datasets['transacoes_do_gateway'][1]}, parse_dates=datasets['transacoes_do_gateway'][2])
        taxas = pd.read_sql_query(datasets['regras_de_taxas'][0], conn, dtype={col: 'category' for col in datasets['regras_de_taxas'][1]}, parse_dates=datasets['regras_de_taxas'][2])
        prazos = pd.read_sql_query(datasets['prazos_de_liquidacao'][0], conn, dtype={col: 'category' for col in datasets['prazos_de_liquidacao'][1]}, parse_dates=datasets['prazos_de_liquidacao'][2])
        adquirentes = pd.read_sql_query(datasets['liquidacao_das_adquirentes'][0], conn, dtype={col: 'category' for col in datasets['liquidacao_das_adquirentes'][1]}, parse_dates=datasets['liquidacao_das_adquirentes'][2])
        estabelecimentos = pd.read_sql_query(datasets['estabelecimentos'][0], conn, dtype={col: 'category' for col in datasets['estabelecimentos'][1]}, parse_dates=datasets['estabelecimentos'][2])

    return gateway, taxas, prazos, adquirentes, estabelecimentos


datasets = {
    # 'dataset': [
    #             'query',
    #             ['colunas_categoricas'], 
    #             ['colunas_datetime']
    #            ]
    'transacoes_do_gateway': [
                        'SELECT * FROM transacoes_do_gateway;', 
                        ['status', 'payment_method', 'card_brand', 'currency', 'transaction_channel', 'response_description'],
                        ['transaction_date','capture_date','cancellation_date', 'updated_at']
                        ],
    'regras_de_taxas': [
                        'SELECT * FROM regras_de_taxas;',
                        ['payment_method', 'card_brand', 'merchant_category'],
                        ['effective_start_date', 'effective_end_date']
                        ],
    'prazos_de_liquidacao': [
                        'SELECT * FROM prazos_de_liquidacao;',
                        ['payment_method', 'installment_range', 'term_type', 'business_day_roll'],
                        ['effective_start_date', 'effective_end_date']
                        ],
    'liquidacao_das_adquirentes': [
                        'SELECT * FROM liquidacao_das_adquirentes;',
                        ['settlement_status', 'payment_method', 'currency'],
                        ['transaction_date', 'settlement_date', 'expected_settlement_date', 'report_date']
                        ],
    'estabelecimentos': [
                        'SELECT * FROM estabelecimentos;',
                        ['merchant_category', 'state'],
                        ['onboarding_date']
                        ]
}

dataframes = carregar(datasets)