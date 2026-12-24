import facts from './facts.json';

export const REPO = 'https://github.com/Anshuman115/tokenburn';
export const INSTALL = 'curl -fsSL https://raw.githubusercontent.com/Anshuman115/tokenburn/main/install.sh | sh';
export const DMG = `${REPO}/releases/download/v${facts.version}/Tokenburn-${facts.version}.dmg`;
