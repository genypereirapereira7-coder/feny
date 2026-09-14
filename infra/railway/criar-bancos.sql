-- Um banco pra cada serviço, dentro do mesmo PostgreSQL que o Django já usa.
-- Rode uma vez só, antes do primeiro deploy (passo a passo no README.md).
--
-- Separados de propósito, e não por capricho: Typebot e Evolution API usam
-- Prisma, e dois apps Prisma no mesmo banco disputam a mesma tabela de controle
-- de migração (`_prisma_migrations`) — um passa a achar que o outro apagou as
-- migrações dele e o deploy trava. Os dois ainda têm uma tabela chamada
-- `Typebot`, cada um com um formato diferente.
--
-- O banco do Django fica onde está: as tabelas dele não conflitam com nada
-- disso, mas também não há motivo pra misturar sistema da empresa com dado de
-- ferramenta de terceiro no mesmo lugar.
CREATE DATABASE typebot;
CREATE DATABASE evolution;
