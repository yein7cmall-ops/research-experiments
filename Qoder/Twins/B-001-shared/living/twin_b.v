`timescale 1ns/1ps
`default_nettype none
module twin_b #(parameter integer CPB=50)(input wire clk,reset_n,uart_rx,output wire uart_tx);
    // rev2 reset release, power-on delay and RX synchronizer.
    reg [2:0] sync;
    reg [7:0] por;
    always @(posedge clk or negedge reset_n)
        if (!reset_n) sync <= 7;
        else sync <= {sync[1:0],1'b0};
    always @(posedge clk)
        if (sync[2]) por <= 0;
        else if (!(&por)) por <= por + 1'b1;
    wire rst = sync[2] || !(&por);

    reg [1:0] rx;
    reg [15:0] tick;
    reg [3:0] bitno;
    reg [7:0] data;
    reg valid, framing_error;
    always @(posedge clk) begin
        rx <= {rx[0],uart_rx};
        valid <= 0;
        framing_error <= 0;
        if (rst) begin
            bitno <= 0; tick <= 0; data <= 0; rx <= 3;
        end else if (bitno == 0) begin
            if (!rx[1]) begin tick <= CPB/2-1; bitno <= 1; end
        end else if (tick != 0) tick <= tick - 1'b1;
        else begin
            tick <= CPB-1;
            if (bitno == 1) bitno <= rx[1] ? 0 : 2;
            else if (bitno == 10) begin
                valid <= rx[1]; framing_error <= !rx[1]; bitno <= 0;
            end else begin data <= {rx[1],data[7:1]}; bitno <= bitno + 1'b1; end
        end
    end

    function [15:0] crc_byte;
        input reg [15:0] prev;
        input reg [7:0] b;
        reg [15:0] c;
        integer k;
        begin
            c = prev ^ {b,8'h00};
            for (k=0; k<8; k=k+1)
                c = (c << 1) ^ (c[15] ? 16'h1021 : 16'h0000);
            crc_byte = c;
        end
    endfunction

    localparam [2:0] RECEIVE=0, HEADER=1, ISSUE=2, WAIT_DONE=3,
                     SEND_WORD=4, CRC_LO=5, CRC_HI=6, FETCH=7;
    reg [2:0] state;
    reg [9:0] pos;
    reg [18:0] timeout;
    reg query;
    reg [15:0] tag, crc;
    reg [7:0] crc_low, flags;
    reg [255:0] world;
    reg [127:0] flickers;
    reg [6:0] index;
    reg [2:0] lane;
    reg [47:0] word_out;
    wire [9:0] crc_pos = query ? 10'd5 : 10'd566;

    // Frame offsets 38..549. Assemble four bytes before writing one RAM word.
    reg [31:0] random_mem [0:127];
    reg [23:0] partial;
    reg [31:0] randoms;
    wire [9:0] offset = pos - 10'd38;
    always @(posedge clk) begin
        if (state == RECEIVE && valid && !query && pos >= 38 && pos < 550) begin
            partial <= {data,partial[23:8]};
            if (offset[1:0] == 3) random_mem[offset[8:2]] <= {data,partial};
        end
        randoms <= random_mem[index];
    end

    wire start = state == ISSUE;
    wire done;
    wire [47:0] result;
    learn core(.clk(clk),.rst(rst),.start(start),.flags(flags),.world(world),
               .randoms(randoms),.flicker(flickers[0]),.index(index),
               .done(done),.result(result));

    reg [7:0] tx_byte;
    always @* begin
        case (state)
            HEADER: case (lane)
                0: tx_byte = "C";
                1: tx_byte = "Y";
                2: tx_byte = query ? "?" : "3";
                3: tx_byte = tag[7:0];
                default: tx_byte = tag[15:8];
            endcase
            SEND_WORD: tx_byte = word_out[7:0];
            CRC_LO: tx_byte = crc[7:0];
            default: tx_byte = crc[15:8];
        endcase
    end
    reg [9:0] tx_shift;
    reg [3:0] bits_left;
    reg [15:0] tx_tick;
    wire take = bits_left == 0 && (state == HEADER || state == SEND_WORD ||
                                  state == CRC_LO || state == CRC_HI);
    assign uart_tx = tx_shift[0];
    always @(posedge clk) begin
        if (rst) begin
            tx_shift <= 10'h3ff; bits_left <= 0; tx_tick <= 0;
        end else if (take) begin
            tx_shift <= {1'b1,tx_byte,1'b0}; bits_left <= 10; tx_tick <= CPB-1;
        end else if (bits_left != 0) begin
            if (tx_tick != 0) tx_tick <= tx_tick - 1'b1;
            else begin
                tx_shift <= {1'b1,tx_shift[9:1]};
                bits_left <= bits_left - 1'b1; tx_tick <= CPB-1;
            end
        end
    end

    // Only a matching full CRC can leave RECEIVE. Payload storage is fully
    // overwritten before use; no reset or asynchronous read port on RAM.
    always @(posedge clk) begin
        if (rst) begin
            state <= RECEIVE; pos <= 0; timeout <= 0; query <= 0;
            crc <= 16'hffff; index <= 0; lane <= 0;
        end else case (state)
            RECEIVE: begin
                if (framing_error) pos <= 0;
                else if (valid) begin
                    timeout <= 0;
                    if (pos == 0 || (pos == 1 && data != "X") ||
                        (pos == 2 && data != "3" && data != "?")) begin
                        pos <= (data == "C") ? 1 : 0;
                        crc <= crc_byte(16'hffff,8'h43);
                    end else if (pos == crc_pos) begin
                        crc_low <= data; pos <= pos + 1'b1;
                    end else if (pos > crc_pos) begin
                        pos <= 0;
                        if ({data,crc_low} == crc) begin
                            state <= HEADER; lane <= 0; index <= 0; crc <= 16'hffff;
                        end
                    end else begin
                        crc <= crc_byte(crc,data); pos <= pos + 1'b1;
                        case (pos)
                            2: query <= data == "?";
                            3: tag[7:0] <= data;
                            4: tag[15:8] <= data;
                            5: flags <= data;
                            default: begin
                                if (pos >= 6 && pos < 38) world <= {data,world[255:8]};
                                if (pos >= 550) flickers <= {data,flickers[127:8]};
                            end
                        endcase
                    end
                end else if (pos != 0) begin
                    if (&timeout) pos <= 0;
                    else timeout <= timeout + 1'b1;
                end
            end
            HEADER: if (take) begin
                crc <= crc_byte(crc,tx_byte);
                if (lane == 4) begin lane <= 0; state <= query ? CRC_LO : ISSUE; end
                else lane <= lane + 1'b1;
            end
            FETCH: state <= ISSUE; // synchronous RAM read after index change
            ISSUE: state <= WAIT_DONE;
            WAIT_DONE: if (done) begin word_out <= result; state <= SEND_WORD; end
            SEND_WORD: if (take) begin
                crc <= crc_byte(crc,tx_byte);
                word_out <= {8'h00,word_out[47:8]};
                if (lane == 5) begin
                    lane <= 0;
                    if (index == 127) state <= CRC_LO;
                    else begin
                        index <= index + 1'b1;
                        flickers <= {1'b0,flickers[127:1]};
                        state <= FETCH;
                    end
                end else lane <= lane + 1'b1;
            end
            CRC_LO: if (take) state <= CRC_HI;
            CRC_HI: if (take) state <= RECEIVE;
            default: begin state <= RECEIVE; pos <= 0; end
        endcase
    end
endmodule
`default_nettype wire
