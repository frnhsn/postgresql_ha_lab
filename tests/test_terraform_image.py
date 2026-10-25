from pathlib import Path
import unittest


PROJECT = Path(__file__).resolve().parents[1]
EXPECTED_IMAGE = (
    "https://cloud-images.ubuntu.com/releases/noble/release-20261017/"
    "ubuntu-24.04-server-cloudimg-amd64.img"
)
class TerraformImagePlanTests(unittest.TestCase):
    def test_database_vm_plan_uses_the_direct_canonical_image_url(self):
        main = (PROJECT / "terraform" / "libvirt" / "main.tf").read_text()
        self.assertIn(f'default     = "{EXPECTED_IMAGE}"', (PROJECT / "terraform" / "libvirt" / "variables.tf").read_text())
        self.assertIn("capacity = 10 * 1024 * 1024 * 1024", main)


if __name__ == "__main__":
    unittest.main()
