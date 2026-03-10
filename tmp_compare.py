import csv

try:
    with open('results/spider_results_baseline.csv', encoding='utf-8') as f:
        base = {r['question']: r for r in csv.DictReader(f)}
    with open('results/spider_results_valuerag.csv', encoding='utf-8') as f:
        val = {r['question']: r for r in csv.DictReader(f)}
    
    better = 0
    worse = 0
    print('--- WHERE VALUERAG BEAT BASELINE ---')
    for q in base:
        if q in val:
            b_corr = base[q]['correct'] == 'True'
            v_corr = val[q]['correct'] == 'True'
            if v_corr and not b_corr:
                print(f"Q: {q}")
                print(f"  Baseline SQL: {base[q]['pred_sql'].replace(chr(10), ' ')}")
                print(f"  ValueRAG SQL: {val[q]['pred_sql'].replace(chr(10), ' ')}\n")
                better += 1
            elif b_corr and not v_corr:
                print(f"--- WHERE VALUERAG BROKE BASELINE ---")
                print(f"Q: {q}")
                print(f"  Baseline SQL: {base[q]['pred_sql'].replace(chr(10), ' ')}")
                print(f"  ValueRAG SQL: {val[q]['pred_sql'].replace(chr(10), ' ')}\n")
                worse += 1

    print(f'\nValueRAG Fixed {better} questions that Baseline failed.')
    print(f'ValueRAG Broke {worse} questions that Baseline passed.')
except Exception as e:
    print('Error:', e)
