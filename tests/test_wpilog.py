import tempfile
from pathlib import Path
from pykit.logtable import LogTable
from pykit.wpilog.wpilogwriter import WPILOGWriter
from pykit.wpilog.wpilogreader import WPILOGReader


def test_wpilog_writer_and_reader_roundtrip():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "test.wpilog")
        writer = WPILOGWriter(log_path)
        writer.start()

        table1 = LogTable(1000, "/")
        table1.put("BatteryVoltage", 12.6)
        table1.put("RobotEnabled", True)
        table1.put("MatchName", "Qualification 1")
        writer.putTable(table1)

        table2 = LogTable(2000, "/")
        table2.put("BatteryVoltage", 12.4)
        table2.put("RobotEnabled", True)
        table2.put("Drive/LeftEncoder", 1024)
        writer.putTable(table2)

        writer.close()

        # Read back log using WPILOGReader
        reader = WPILOGReader(log_path)
        reader.start()
        
        read_table = LogTable(0, "/")
        has_data = reader.updateTable(read_table)
        assert has_data is True
        assert read_table.get("BatteryVoltage", 0.0) == 12.6
        assert read_table.get("RobotEnabled", False) is True
        assert read_table.get("MatchName", "") == "Qualification 1"
