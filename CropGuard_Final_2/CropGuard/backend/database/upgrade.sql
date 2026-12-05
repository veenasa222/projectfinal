-- Adds farmer + contract status to an EXISTING database (keeps your data).  Run once:
--   mysql -u root -p < database/upgrade.sql
USE cropguard;
ALTER TABLE plots
  ADD COLUMN farmer_name VARCHAR(100) NULL AFTER notes,
  ADD COLUMN contract_status ENUM('none','shortlisted','contracted','rejected') NOT NULL DEFAULT 'none' AFTER farmer_name;
UPDATE plots SET farmer_name='Demo Farmer A' WHERE name='Nizamabad North Farm';
UPDATE plots SET farmer_name='Demo Farmer B' WHERE name='Karimnagar River Field';
UPDATE plots SET farmer_name='Demo Farmer C' WHERE name='Mahabubnagar Dry Plot';
UPDATE plots SET farmer_name='Demo Farmer D' WHERE name='Warangal Plot 4';
UPDATE plots SET farmer_name='Demo Farmer E' WHERE name='Medak Pulse Field';
UPDATE plots SET farmer_name='Demo Farmer F' WHERE name='Adilabad East';
