#!/usr/bin/env python3
#
import os, subprocess
import json
import sys

from . import get_ubuntu_release

SYSTEM_ROOT = '/'

# Fallback when PATCHES is not in the environment. sudo may drop the
# environment ("-E is ignored"), so guess from the other markers.
def get_patch_variant():
  variant = os.environ.get('PATCHES')
  if variant:
    return variant
  for env_var, guess in [('WCE_TRIAGE_DISK', 'triage'),
                         ('WCE_SERVER', 'server'),
                         ('WCE_DESKTOP', 'desktop')]:
    if os.environ.get(env_var) == 'true':
      print("PATCHES not set. Using '%s' from %s." % (guess, env_var))
      return guess
  print("PATCHES not set and no WCE_* marker in environment. Using 'desktop'.")
  return 'desktop'

# Big GRUB menu font for the triage stick; see patches/*/triage/etc/default/grub (GRUB_FONT).
GRUB_FONT_TTF = '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
GRUB_FONT_SIZE = 32
GRUB_FONT_FILE = '/boot/grub/fonts/DejaVuSansMono%d.pf2' % GRUB_FONT_SIZE

def make_grub_font():
  """Generate the large GRUB font. Without it, update-grub ignores GRUB_FONT
  and the menu is tiny on 4K panels."""
  os.makedirs(os.path.dirname(GRUB_FONT_FILE), exist_ok=True)
  subprocess.run(['grub-mkfont', '-s', str(GRUB_FONT_SIZE), '-o', GRUB_FONT_FILE, GRUB_FONT_TTF], check=True)
  pass

class patch_plan:
  def __init__(self, rootdepth, direc, file):
    self.rootdepth = rootdepth
    self.dir = direc
    self.file = file
    self.plans = []
    self.plan()
    pass

  def plan(self):
    tree = self.dir.split('/') # this should be a path delim..
    tree = tree[1:]
    tree.append(self.file)
    target = os.path.join(SYSTEM_ROOT, '/'.join(tree[self.rootdepth-1:]))
    source = self.dir+"/"+self.file
    if os.path.splitext(self.file)[1] == '.diff':
      # remove .diff at the end.
      target = target[:-5]
      self.plans.append("Patch %s with %s" % (target, source))
      self.plans.append(['patch', '--forward', target, source])
      pass
    else:
      # when you copy, make sure to copy the filemode
      self.plans.append("copy: %s/%s --> %s" % (self.dir, self.file, target))
      target_dir = os.path.dirname(target)

      self.plans.append(['mkdir', '-p', target_dir])

      # FIXME: metadata manipulation needs implementation.
      metadata_file = os.path.join(self.dir, ".metadata.json")
      metadata = {}
      if os.path.exists(metadata_file):
        with open(metadata_file) as metadata_fd:
          metadata = json.load(metadata_fd)
          pass
        pass
      if metadata:
        if "mode" in metadata:
          os.chmod(self.dir, int(metadata["mode"], 8))
          pass
        pass

      self.plans.append(['cp', '-p', source, target])
      try:
        dirstat = os.stat(os.path.dirname(target_dir))
        self.plans.append(['chown', "%d:%d" % (dirstat.st_uid,dirstat.st_gid), target])
      except FileNotFoundError:
        # 
        pass

      pass
    pass
  
  def explain(self):
    for plan in self.plans:
      if isinstance(plan, str):
        print (plan)
        pass
      elif isinstance(plan, list):
        print (' '.join(plan))
        pass
      pass
    pass

  def exec(self):
    for plan in self.plans:
      if isinstance(plan, list):
        subprocess.run(plan)
        pass
      pass
    pass
  pass


class plan_builder:
  def __init__(self):
    self.plans = []
    self.rootdepth = 0
    pass

  def traverse_dir(self, direc):
    if not os.path.isdir(direc):
      print("Patch directory %s does not exist. Skipping." % direc)
      return
    self.rootdepth = len(direc.split('/'))
    self._traverse_dir(direc)
    pass

  def _traverse_dir(self, direc):
    dirs = []
    for entity in os.listdir(direc):
      longpath = os.path.join(direc, entity)
      if os.path.isdir(longpath):
        dirs.append(longpath)
      elif os.path.isfile(longpath):
        if entity.endswith('.metadata.json'):
          continue
        self.plans.append(patch_plan(self.rootdepth, direc, entity))
        pass
      pass

    for subdir in dirs:
      self._traverse_dir(subdir)
      pass
    pass

  def explain(self):
    for plan in self.plans:
      plan.explain()
      pass
    pass

  def execute(self):
    for plan in self.plans:
      plan.exec()
      pass
    pass
  pass


if __name__ == "__main__":
  ubuntu_release = get_ubuntu_release()
  if ubuntu_release is None:
    print("Cannot determine Ubuntu release from /etc/lsb-release.")
    sys.exit(1)
    pass

  patch_dir = os.path.dirname(__file__)
  patch_source_root = os.path.join(patch_dir, 'patches', ubuntu_release)
  if not os.path.isdir(patch_source_root):
    print("No patches for Ubuntu %s (%s missing)." % (ubuntu_release, patch_source_root))
    sys.exit(1)
    pass

  COMMON_PATCH_SRC = os.path.join(patch_source_root, "common")
  VARIANT_PATCH_SRC = os.path.join(patch_source_root, get_patch_variant())

  builder = plan_builder()
  builder.traverse_dir(COMMON_PATCH_SRC)
  builder.traverse_dir(VARIANT_PATCH_SRC)
  builder.explain()
  if os.getuid() == 0:
    builder.execute()
    #
    if get_patch_variant() == 'triage':
      make_grub_font()
      pass
    subprocess.run(['systemctl', 'daemon-reload'])
    subprocess.run(['systemctl', 'enable', 'wce-console-font.service'])
    subprocess.run(['update-grub'])
    subprocess.run(['update-initramfs', '-u'])
  else:
    print("For non-root, this is explanation only.")
    pass
  pass
