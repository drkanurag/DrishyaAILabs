-- Demo Plant Seed Data (Clearly labeled SIMULATION)
INSERT INTO sites (site_id, name, region, timezone, environment)
VALUES ('sagd-demo-01', 'SAGD Demo Plant', 'North Operations', 'UTC', 'SIMULATION')
ON CONFLICT (site_id) DO NOTHING;

INSERT INTO roles (role_name, permissions) VALUES
('operator', '["read:all", "acknowledge:alarms", "create:incidents", "submit:feedback", "ask:copilot"]'),
('engineer', '["read:all", "acknowledge:alarms", "create:incidents", "submit:feedback", "ask:copilot", "propose:rationalization"]'),
('admin', '["read:all", "write:all", "approve:rationalization", "manage:models"]')
ON CONFLICT (role_name) DO NOTHING;

INSERT INTO process_units (unit_id, site_id, name, console_id, description) VALUES
('unit-evap', 'sagd-demo-01', 'Evaporator Train A', 'CONSOLE-EVAP', 'Produced water evaporation and steam recovery unit'),
('unit-sep', 'sagd-demo-01', 'Separator & Treating', 'CONSOLE-SEP', 'Oil-water separation and emulsion treating'),
('unit-util', 'sagd-demo-01', 'Utilities & Boilers', 'CONSOLE-UTIL', 'Steam generation and cooling water circulation')
ON CONFLICT (unit_id) DO NOTHING;

INSERT INTO assets (asset_id, site_id, unit_id, name, asset_type, criticality) VALUES
('P-204', 'sagd-demo-01', 'unit-evap', 'Centrifugal Pump P-204', 'Pump', 'HIGH'),
('HX-03', 'sagd-demo-01', 'unit-evap', 'Heat Exchanger HX-03', 'Heat Exchanger', 'HIGH'),
('V-110', 'sagd-demo-01', 'unit-sep', 'Control Valve V-110', 'Valve', 'MEDIUM'),
('T-301', 'sagd-demo-01', 'unit-sep', 'Surge Tank T-301', 'Tank', 'MEDIUM'),
('B-102', 'sagd-demo-01', 'unit-util', 'Steam Boiler B-102', 'Boiler', 'HIGH')
ON CONFLICT (asset_id) DO NOTHING;

INSERT INTO asset_relationships (relationship_id, site_id, source_asset_id, target_asset_id, relationship_type, direction) VALUES
('rel-1', 'sagd-demo-01', 'T-301', 'P-204', 'FEEDS', 'DOWNSTREAM'),
('rel-2', 'sagd-demo-01', 'P-204', 'HX-03', 'DISCHARGES_TO', 'DOWNSTREAM'),
('rel-3', 'sagd-demo-01', 'HX-03', 'V-110', 'REGULATED_BY', 'DOWNSTREAM'),
('rel-4', 'sagd-demo-01', 'B-102', 'HX-03', 'SUPPLIES_STEAM_TO', 'DOWNSTREAM')
ON CONFLICT (relationship_id) DO NOTHING;
