"""Keep only the Banff rows of a hardness-fix table:  python banff_rows.py IN.parquet OUT.parquet"""
import sys
import pandas as pd
df = pd.read_parquet(sys.argv[1])
out = df[df['area'] == 'banff']
assert len(out) and len(out) < len(df), (len(out), len(df))
out.to_parquet(sys.argv[2]); print('rows', len(df), '->', len(out), 'areas', sorted(out['area'].unique()))
