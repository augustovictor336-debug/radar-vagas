# docs/ — o painel publicado

`index.html` e uma copia do painel gerado (`relatorios\ultimo.html`), servida
pelo GitHub Pages. O painel e autossuficiente: CSS e JavaScript vao embutidos
no proprio arquivo, por isso nao ha nada mais aqui.

**Esta copia mostra dados reais de busca por emprego** — vagas avaliadas, notas
e quais candidaturas foram enviadas — e por isso o arquivo leva
`<meta name="robots" content="noindex, nofollow">`, que pede aos buscadores
para nao indexar. Quem tiver o endereco continua conseguindo abrir: num site de
projeto do GitHub Pages nao existe meio-termo, porque Pages privado so existe
no plano Enterprise.

As pastas `candidaturas\` NAO sao publicadas: cada uma tem nome completo,
e-mail, telefones e bairro nas respostas de formulario. Os botoes "Pacote" do
painel publicado apontam para elas e por isso nao abrem nada.

O painel e refeito todo dia as 07:30. Para atualizar o que esta no ar:

    copy relatorios\ultimo.html docs\index.html
    git add docs/index.html && git commit -m "Atualiza o painel publicado" && git push
