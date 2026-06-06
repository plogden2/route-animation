const min = 18;
const [major] = process.versions.node.split('.').map(Number);
if (major < min) {
  console.error(
    `\nNode.js ${process.versions.node} is too old for this project.\n` +
      `Please use Node ${min}+ (Node 20 LTS recommended).\n` +
      `  nvm:  nvm install 20 && nvm use\n` +
      `  fnm:  fnm use\n` +
      `  Or install from https://nodejs.org/\n`,
  );
  process.exit(1);
}
