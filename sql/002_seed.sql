INSERT INTO users (id, name, email, age, location) VALUES
    ('11111111-1111-4111-8111-111111111101', 'Ana Silva', 'ana@example.com', 28, 'São Paulo'),
    ('11111111-1111-4111-8111-111111111102', 'Bruno Costa', 'bruno@example.com', 34, 'Rio de Janeiro'),
    ('11111111-1111-4111-8111-111111111103', 'Carla Mendes', 'carla@example.com', 25, 'São Paulo'),
    ('11111111-1111-4111-8111-111111111104', 'Diego Lima', 'diego@example.com', 41, 'Belo Horizonte'),
    ('11111111-1111-4111-8111-111111111105', 'Elena Souza', 'elena@example.com', NULL, 'Curitiba')
ON CONFLICT (id) DO NOTHING;

INSERT INTO products (id, name, price, description) VALUES
    ('22222222-2222-4222-8222-222222222201', 'Teclado Mecânico', 299.90, 'Switch tactile'),
    ('22222222-2222-4222-8222-222222222202', 'Mouse Sem Fio', 149.50, 'Sensor óptico 16000 DPI'),
    ('22222222-2222-4222-8222-222222222203', 'Monitor 27 4K', 1899.00, 'Painel IPS 60Hz'),
    ('22222222-2222-4222-8222-222222222204', 'Cabo USB-C 2m', 49.90, 'Carregamento rápido 100W'),
    ('22222222-2222-4222-8222-222222222205', 'Suporte de Notebook', 89.00, NULL)
ON CONFLICT (id) DO NOTHING;
