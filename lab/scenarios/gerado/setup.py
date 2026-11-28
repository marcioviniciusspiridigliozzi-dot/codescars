import gzip, os, subprocess, sys
d = sys.argv[1]
os.makedirs(os.path.join(d, "data"), exist_ok=True)  # git não versiona pasta vazia
with gzip.GzipFile(os.path.join(d, "data", "tabela.csv.gz"), "wb", mtime=0) as f:
    f.write("codigo;descricao\nA01;Consulta\nA02;Retorno\n".encode())
subprocess.run([sys.executable, os.path.join(d, "tools", "gen_codes.py")], check=True)
