"""Inspect a transfer approval rule and convert ETH to wei without sending funds."""

from argparse import ArgumentParser

if __name__ == "__main__":
    from agno.tools.evm import EvmTools
    from eth_account import Account
    from web3 import Web3

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--disable", action="store_true", help="Remove the transfer tool."
    )
    args = parser.parse_args()

    # Use a new, unfunded account. No wallet or network settings are needed.
    tools = EvmTools(
        private_key=Account.create().key.hex(),
        rpc_url="https://example.invalid",
        enable_send_transaction=not args.disable,
        requires_confirmation_tools=[] if args.disable else ["send_transaction"],
    )
    print("0.001 ETH in wei:", Web3.to_wei("0.001", "ether"))
    transfer = tools.get_functions().get("send_transaction")
    if transfer:
        print("Agent confirmation required:", transfer.requires_confirmation)
    else:
        print("Transfer tool disabled.")
    print("No transaction was signed or sent.")
