# alfresco-backup-fake-content

Gera um backup **válido porém leve** de um Alfresco: dump completo do PostgreSQL + `contentstore`
em que arquivos de mimetypes configurados (PDF, Office, imagem, áudio, vídeo...) são substituídos
por um dummy mínimo e válido do mesmo tipo. Os demais arquivos são copiados normalmente.

## Requisitos
Python 3, PyYAML, `pg_dump` e `psql` no PATH (e acesso de leitura ao banco).

## Uso
```bash
cp config.example.yaml config.yaml   # ajuste database/paths/rules
export PGPASSWORD=...
python3 alfresco_backup.py all -c config.yaml            # dump + contentstore
python3 alfresco_backup.py copy-content --dry-run        # só relatório de economia
python3 alfresco_backup.py copy-content --workers 8 --link
```
Saída: `backup/alfresco.dump` (`pg_restore`), `backup/contentstore/`, `backup/manifest.csv`.

## Configuração
`rules` mapeia mimetype (exato ou glob, ex. `image/*`) → arquivo dummy. Exato vence glob; entre globs
vence o mais específico. Mimetypes sem regra e arquivos órfãos (sem registro no DB) são copiados
(`orphans: skip` para ignorá-los). Dummies são regenerados com `python3 gen_dummies.py` (ffmpeg só
para jpg/tif/mp3/mp4/ogg/webm; LibreOffice só para .doc/.xls/.ppt).

## Atenções
- Restaure dump + contentstore na mesma versão do Alfresco e **reindexe** (Solr/ES) no destino.
- `content_size` no banco diverge do tamanho real dos dummies (esperado).
- Execute o dump e a cópia próximos no tempo; arquivos removidos durante a cópia geram aviso, não erro.
- `pg_dump`/`psql` não estavam instalados na máquina de desenvolvimento: o acesso ao DB não foi testado de ponta a ponta.

## Testes
`python3 -m unittest discover -s tests`
