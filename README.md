# Araujo & Viegas | Loja de relógios

A vitrine abre em `/`. **Ver coleção completa** leva à seção com todos os relógios publicados, incluindo busca, filtros e ordenação. **Ver marcas** abre a grade em `/marcas/`. Ao escolher ou trocar de marca, selecione **Linha Premium** ou **Linha C** no popup para ver os relógios correspondentes.

O portal privado fica em `/admin/`. Na seção **Marcas**, consulte, cadastre e edite marcas. Para excluir uma marca vinculada, primeiro altere a marca dos relógios que a usam. Para cadastrar um relógio, informe o nome, selecione uma marca e uma linha e adicione fotos ou vídeos do dispositivo. Ao editar, marque as fotos ou os vídeos que deseja remover. Marque “Exibir na coleção pública” para publicar a galeria.

Ao salvar, o catálogo converte as fotos para WebP, corrige a orientação e reduz o lado maior a até 1.440 pixels. Para fotos maiores que 640 pixels, também gera uma versão leve que o navegador pode escolher conforme a tela.

No cadastro e na edição de marcas, o logotipo é opcional. Envie uma imagem JPG, PNG ou WebP de até 15 MB. O catálogo aplica o mesmo processamento das fotos dos relógios e exibe o logotipo na vitrine.

## Windows

Na pasta do projeto, com o Docker Desktop em modo Linux em execução:

```powershell
docker compose up -d --build --wait
docker compose exec app python manage.py createsuperuser
```

Execute a criação de usuário somente se ainda não houver uma conta. Para alterar a senha, use o menu do portal. A vitrine abre em http://localhost:8080 e o portal em http://localhost:8080/admin/. Para parar o projeto e manter os dados, use `docker compose stop`.

## Linux por IP na rede local

Copie `.env.ip.example` para `.env.ip`. Em `CATALOG_BIND_IP`, informe o IPv4 local do servidor. Em `CATALOG_PORT`, informe uma porta TCP livre, como `8081`.

```sh
docker compose --env-file .env.ip -f compose.yaml -f compose.ip.yaml up -d --build --wait
```

A vitrine e o portal abrem em `http://<IP-do-servidor>:<porta>/` e `http://<IP-do-servidor>:<porta>/admin/`. O Docker Compose usa o projeto `araujoeviegas` e mantém o banco e as mídias em volumes próprios.

## Linux com DuckDNS

1. Copie o projeto para o servidor. Crie o subdomínio no DuckDNS e confirme que o servidor recebe conexões da internet nas portas TCP 80 e 443. Em rede com roteador, encaminhe as duas portas para o servidor. A configuração fornecida usa IPv4 público alcançável.
2. Copie `.env.production.example` para `.env.production`. Em `DUCKDNS_SUBDOMAIN`, coloque somente o prefixo. Grave o token do DuckDNS no arquivo `secrets/duckdns-token.txt`, mantendo o acesso restrito ao dono do arquivo.
3. Monte a aplicação com o arquivo de produção explícito. O serviço DuckDNS atualiza o IPv4 ao iniciar e a cada cinco minutos. O Caddy emite e renova o certificado assim que o DNS apontar para o servidor.

```sh
docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml up -d --build --wait
docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml logs --tail 30 duckdns caddy
docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml exec app python manage.py createsuperuser
```

Se você restaurou o banco do Windows, use a conta que já existe. Abra `https://<subdomínio>.duckdns.org/` e `/admin/`. Verifique acesso HTTPS também de uma rede externa.

## Linux atrás do Nginx Proxy Manager

Use este modo quando outro servidor já recebe as conexões públicas nas portas 80 e 443. Copie `.env.proxy.example` para `.env.proxy` e preencha o prefixo DuckDNS, o IP privado do servidor da aplicação e o IP de saída do proxy.

```sh
docker compose --env-file .env.proxy -f compose.yaml -f compose.proxy.yaml up -d --build --wait
```

No Nginx Proxy Manager, encaminhe o domínio para o IP privado da aplicação em HTTP na porta 8080. Emita o certificado Let's Encrypt no proxy e ative Force SSL. O Caddy aceita conexões diretas à porta 8080 somente do IP do proxy. O Django usa o protocolo encaminhado pelo proxy para os redirecionamentos e cookies de sessão.

Para ativar a atualização automática do IPv4, grave apenas o token em `secrets/duckdns-token.txt` com acesso restrito e suba o serviço DuckDNS adicional.

```sh
docker compose --env-file .env.proxy -f compose.yaml -f compose.proxy.yaml -f compose.ddns.yaml up -d duckdns
docker compose --env-file .env.proxy -f compose.yaml -f compose.proxy.yaml -f compose.ddns.yaml logs --tail 20 duckdns
```

## Levar os dados do Windows ao Linux

Se quiser aproveitar os cadastros feitos no teste, pare a aplicação enquanto copia os dois volumes. Faça a cópia em uma pasta nova. O diretório `backup/data` contém o banco e a chave de sessão. Proteja os dois diretórios durante a transferência.

```powershell
New-Item -ItemType Directory backup
docker compose stop app
docker compose cp app:/data ./backup/data
docker compose cp app:/media ./backup/media
docker compose start app
```

Copie a pasta `backup` para a raiz do projeto no Linux. Restaure em uma instalação nova, antes de cadastrar relógios ou criar uma conta no servidor. Para o modo com proxy, use `.env.proxy` e `compose.proxy.yaml` nos comandos de restauração.

```sh
docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml run --build --rm --no-deps -T --user root -v "$PWD/backup:/backup:ro" app sh -c 'test -f /backup/data/db.sqlite3 && test -f /backup/data/secret.key && test -d /backup/media && test ! -e /data/db.sqlite3 && cp -a /backup/data/. /data/ && cp -a /backup/media/. /media/ && chown -R 10001:10001 /data /media && chmod 600 /data/secret.key'
docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml up -d --wait
```

Os volumes `catalog-data` e `catalog-media` mantêm os dados entre atualizações de imagem. `docker compose down -v` apaga esses volumes.

## Identidade visual

Em `catalogo/static/catalogo/marca/` estão o símbolo AV extraído da imagem de referência, a logo horizontal e a logo vertical com a assinatura “Relógios • Semijoias • Acessórios”. Todos os arquivos têm fundo transparente. Os SVGs incorporam o mesmo recorte raster do símbolo, de 300 × 272 pixels. As versões com nome usam texto vetorial em prateado para fundos escuros e azul-marinho para fundos claros.

## Imagem de abertura

Imagem decorativa gerada com ImageGen e otimizada em WebP em `catalogo/static/catalogo/mecanismo.webp`.

<details>
<summary>Prompt usado</summary>

Photorealistic editorial hero photograph for a refined Brazilian luxury watch catalog, 3:2 landscape, intended to be cropped to an ultra-wide website hero. Close-up of an unbranded mechanical watch movement on the RIGHT half only, exclusively raw mechanism, no dial, straps or complete watch for sale. Place a large precision cut circular champagne-brass balance wheel with brushed silver Geneva-striped bridges and 2 tiny muted ruby bearings from x=58% through 96%, theatrical but diffused studio light, near life-size architectural forms, mechanically coherent details, severe contemporary high-end art direction, muted silver and light champagne reflections. LEFT 50% low detail soft dark warm graphite shadows with no isolated bright objects, unified backdrop for ivory overlaid website typography. Dark charcoal and muted mineral taupe palette, no blue or saturated yellows, no logos, text, numerals, watermarks, borders, inscriptions, lettering or graphic overlays. The frame should feel like high-end Swiss watch photography for a print campaign. Avoid excessive bloom, overly ornate mechanisms, deep black crush. Main detail centered y=50%, right-heavy horizontal composition.

</details>
