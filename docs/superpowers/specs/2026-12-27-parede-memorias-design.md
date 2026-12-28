# Parede de memórias: desenho

Aprovado pelo Joel em 27/12/2026. Itens marcados com (proposta) são escolhas do Claude, ainda sem confirmação.

## Intenção
Achar os momentos importantes nas fotos do Immich (8.908 fotos na conta do Joel) e escolher cerca de 4 fotos distintas de cada um, para imprimir em estilo Polaroid, com data e local, e encher uma parede de recordações. Primeiro a conta do Joel, depois a da esposa.

## Objetivos
1. Achar momentos: dias com volume acima do normal, viagens (GPS longe de casa), datas informadas, Natal e Ano Novo, favoritas e pessoas importantes.
2. Dar nota a cada momento e mostrar a lista completa, da maior para a menor. Sem limite de quantidade: primeiro coletar, depois decidir a parede.
3. Escolher 4 por momento, tirando prints, repetidas, borradas e baixa resolução, e variando grupo, retrato, lugar e detalhe.
4. Revisar pelo celular: descartar momentos, trocar fotos pelas reservas, corrigir a legenda e ver o corte.
5. Entregar: álbum "Parede" no Immich, pasta com os originais e pasta com as Polaroids prontas.

## Polaroid
- Moldura branca com base maior; legenda com local e data, ex.: "Praia do Forte, BA · 14 jan 2023".
- Local vem da cidade/estado que o Immich já calcula. Sem GPS: sugere o local da foto mais próxima no tempo dentro do mesmo momento; se não houver, a revisão destaca "sem local" para o Joel preencher.
- Todo o texto da Polaroid (local, data, frase livre) é editável na revisão, com prévia, antes de gerar a imagem de impressão.
- Formato clássico 8,8 x 10,7 cm, imagem quadrada de 7,9 cm, 300 dpi (proposta). Medidas configuráveis.
- Corte quadrado centrado nos rostos, ajustável na revisão (proposta).
- O original nunca é alterado; a Polaroid é um arquivo novo.

## Fora do escopo
Definir tamanho da parede ou total de fotos; apagar, editar ou mover mídias; mexer no servidor ou no Postgres do Immich; enviar fotos para serviços externos.

## Restrições
- Immich 4.0.1, só pela API oficial. Uma chave por conta, sem permissão de apagar, guardada em `.env` fora do git.
- Fotos, miniaturas e resultados ficam na rede local e fora do git.
- Página de revisão sem login, só na rede local (decisão do Joel, 27/12/2026).
- Roda na VM dev (4 CPUs, sem GPU). Alice é opcional.
- Dados separados por conta; momentos presentes nas duas são marcados para não imprimir em dobro.

## Abordagens
- **Programa pequeno próprio sobre a API (escolhida):** faz o fluxo inteiro e tem revisão humana; exige construir.
- Projeto pronto: nenhum encontrado cobre o fluxo; os próximos geram vídeo ou não foram testados no Immich 4.
- Só álbuns manuais e busca do Immich: nada a construir, mas a triagem de 8.908 fotos fica toda na mão.

## A cargo de quem constrói
Linguagem, limiares de detecção (calibrar com os dados reais), modelo de nota estética (só desempate; favoritas e pessoas pesam mais) e visual da página de revisão.
