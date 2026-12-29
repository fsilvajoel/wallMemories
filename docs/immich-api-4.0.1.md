# Contrato da API do Immich 4.0.1 usado neste projeto

Fonte: `open-api/immich-openapi-specs.json` e `server/src/services/metadata.service.ts` na tag `v4.0.1`. Os nomes abaixo são literais. Não existe nenhum outro formato: não criar alternativas nem nomes de reserva. Exemplos com dados inventados. Prefixo `/api`, cabeçalho `x-api-key`.

## GET /users/me
`{"id": "u1", "name": "Teste"}`

## POST /search/metadata
Pedido: `{"type": "IMAGE", "withExif": true, "withPeople": true, "size": 1000}`; próxima página: o mesmo corpo mais `"page": <nextPage como inteiro>`, até `nextPage` ser nulo. Com estes filtros `nextCursor` vem **sempre nulo**, mesmo havendo mais páginas: não usar (conferido no servidor real em 27/12/2026). Para um álbum: `{"albumIds": ["al1"], "size": 1000}`, também paginado.

Resposta (as fotos ficam em `assets.items`; `assets.nextPage` é texto, ex.: `"2"`, ou nulo):
```json
{"assets": {"count": 1, "nextCursor": null, "nextPage": null, "items": [{
  "id": "f1", "ownerId": "u1", "type": "IMAGE", "originalFileName": "IMG_0001.jpg",
  "originalPath": "/data/f1.jpg", "checksum": "abc=", "duplicateId": null,
  "isFavorite": true, "isTrashed": false, "isOffline": false, "isArchived": false,
  "visibility": "timeline", "width": 3024, "height": 4032,
  "localDateTime": "2023-01-14T15:30:00.000Z", "fileCreatedAt": "2023-01-14T18:30:00.000Z",
  "exifInfo": {"dateTimeOriginal": "2023-01-14T18:30:00.000Z", "timeZone": "UTC-3",
    "make": "Marca", "model": "Modelo", "exifImageWidth": 4032, "exifImageHeight": 3024,
    "latitude": -10.5, "longitude": -40.5, "city": "Cidade Teste", "state": "Estado Teste", "country": "Brasil"},
  "people": [{"id": "p1", "name": "Pessoa Teste", "birthDate": null, "isHidden": false}]
}]}}
```
- Largura e altura: usar `width` e `height` do asset (já consideram a orientação). Os `exifImage*` não consideram.
- **Data sem EXIF:** o Immich grava em `dateTimeOriginal` e `localDateTime` a data do arquivo, sem avisar; o campo não vem nulo. Regra do projeto: a data só é confiável se houver `make`, `model` ou `timeZone`. Senão, `quando=None`.

## POST /search/smart
Pedido: `{"query": "praia", "type": "IMAGE", "takenAfter": "2023-01-14T00:00:00.000Z", "takenBefore": "2023-01-15T00:00:00.000Z", "size": 1000}`. Datas exigem fuso (`Z`). Resposta igual à de `/search/metadata`, em ordem de semelhança.

## GET /people?page=1&size=1000
```json
{"total": 1, "hidden": 0, "hasNextPage": false, "people": [
  {"id": "p1", "name": "Pessoa Teste", "birthDate": "1990-05-20", "isHidden": false, "isFavorite": true}]}
```
Paginação por `page` enquanto `hasNextPage` for `true`. `name` pode ser nulo ou vazio.

## GET /faces?id=<id da foto>
```json
[{"id": "r1", "imageWidth": 1000, "imageHeight": 500,
  "boundingBoxX1": 100, "boundingBoxX2": 300, "boundingBoxY1": 100, "boundingBoxY2": 200, "person": null}]
```

## Arquivos
`GET /assets/{id}/thumbnail?size=preview` e `GET /assets/{id}/original`: corpo binário.

## Álbuns
- `GET /albums?name=Parede&isOwned=true` (nome exato): `[{"id": "al1", "albumName": "Parede"}]`
- `POST /albums` com `{"albumName": "Parede"}`: `{"id": "al1", "albumName": "Parede"}`
- `PUT /albums/{id}/assets` com `{"ids": ["f1"]}`: `[{"id": "f1", "success": true}]`; foto repetida vem com `"success": false, "error": "duplicate"`, o que não é falha. Outro `error` é falha.

## GET /api-keys/me
Devolve a chave usada no pedido: `{"id": "k1", "name": "Parede", "permissions": ["asset.read", "user.read"]}`. Chave com todas as permissões vem como `["all"]`. Não exige permissão específica.
