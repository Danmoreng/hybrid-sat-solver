// Compiled beside the pinned benchmark's AIG and SHA-256 generator modules.
mod aig;
mod sha256;

use sha256::{pad_single_block, Sha256PreimageInstance};
use std::{env, path::Path};

fn bytes(text: &str) -> Vec<u8> {
    text.as_bytes().chunks_exact(2).map(|pair| {
        u8::from_str_radix(std::str::from_utf8(pair).unwrap(), 16).unwrap()
    }).collect()
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let message = bytes(&args[1]);
    let bits: Vec<usize> = args[2].split(',').map(|bit| bit.parse().unwrap()).collect();
    let digest = bytes(&args[3]);
    let target: Vec<_> = digest.chunks_exact(4)
        .map(|word| u32::from_be_bytes(word.try_into().unwrap())).collect();
    let instance = Sha256PreimageInstance::build(
        64, true, pad_single_block(&message), &bits, target.try_into().unwrap());
    assert_eq!(instance.free_bits.iter().map(|(word, bit, _)| word * 32 + bit)
               .collect::<Vec<_>>(), bits);
    instance.aig.write_aiger_binary(Path::new(&args[4]), "").unwrap();
    if let Some(cnf) = args.get(5) {
        let active = instance.aig.active_coi();
        assert_eq!(instance.aig.input_vars.len(), bits.len());
        for (index, &var) in instance.aig.input_vars.iter().enumerate() {
            assert_eq!(var as usize, index + 1);
            assert!(active[var as usize]);
        }
        instance.aig.write_dimacs(Path::new(cnf), false).unwrap();
    }
}
