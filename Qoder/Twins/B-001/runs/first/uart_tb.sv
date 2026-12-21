`timescale 1ns/1ps
// Simulation only: compile with twin_b.v, without the production learn module.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
             input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
             output reg done,output reg [47:0] result);
    integer delay_count;
    always @(posedge clk) begin
        done <= 0;
        if (rst) delay_count <= 0;
        else if (start) begin
            if (delay_count != 0 || done) $fatal(1,"overlapping start");
            delay_count <= index == 65 ? 620 : 1 + index[2:0];
            result <= {flags,flicker,index,randoms};
        end else if (delay_count != 0) begin
            delay_count <= delay_count - 1;
            done <= delay_count == 1;
        end else result <= 'x;
    end
endmodule

module uart_tb;
    localparam integer BIT_NS = 1000;
    reg clk=0, reset_n=0, rx=1;
    wire tx;
    always #10 clk = !clk;
    twin_b dut(clk,reset_n,rx,tx);
    reg [7:0] req[0:567], reply[0:774];
    reg allow_tx=0, allow_core=0;
    integer calls=0;
    integer j;
    always @(posedge clk) begin
        if (reset_n && !allow_tx && tx !== 1'b1) $fatal(1,"unexpected TX");
        if (dut.core.start) begin
            if (!allow_core || calls >= 128 || dut.core.index !== calls[6:0])
                $fatal(1,"unexpected start at %0d",calls);
            if (dut.core.flags !== req[5] || dut.core.flicker !== req[550+calls/8][calls%8])
                $fatal(1,"flags/flicker %0d",calls);
            for (j=0;j<32;j=j+1)
                if (dut.core.world[8*j+:8] !== req[6+j]) $fatal(1,"world %0d",j);
            for (j=0;j<4;j=j+1)
                if (dut.core.randoms[8*j+:8] !== req[38+4*calls+j]) $fatal(1,"randoms %0d",calls);
            calls = calls + 1;
        end
    end

    function automatic [15:0] update(input [15:0] c,input [7:0] b);
        integer n;
        reg feedback;
        begin
            for (n=7;n>=0;n=n-1) begin
                feedback = c[15] ^ b[n];
                c = {c[14:0],1'b0};
                if (feedback) c = c ^ 16'h1021;
            end
            update = c;
        end
    endfunction

    task automatic send(input integer count);
        integer i,k;
        begin
            for (i=0;i<count;i=i+1) begin
                rx=0; #BIT_NS;
                for (k=0;k<8;k=k+1) begin rx=req[i][k]; #BIT_NS; end
                rx=1; #BIT_NS;
            end
        end
    endtask
    task automatic check_reply(input integer count);
        integer i,k;
        reg [7:0] b;
        begin
            for (i=0;i<count;i=i+1) begin
                @(negedge tx); #(BIT_NS/2);
                if (tx !== 0) $fatal(1,"start bit");
                for (k=0;k<8;k=k+1) begin #BIT_NS; b[k]=tx; end
                #BIT_NS;
                if (tx !== 1 || b !== reply[i]) $fatal(1,"byte %0d: %h expected %h",i,b,reply[i]);
            end
        end
    endtask

    task automatic frame(input bit query,input bit corrupt,input [15:0] tag);
        integer i,k,n,m;
        reg [15:0] c;
        begin
            calls=0;
            n=query ? 5 : 566; m=query ? 5 : 773;
            req[0]="C"; req[1]="X"; req[2]=query ? "?" : "3";
            req[3]=tag[7:0]; req[4]=tag[15:8];
            for (i=5;i<n;i=i+1) req[i]=(i*73) ^ (i>>2) ^ tag;
            c='1;
            for (i=0;i<n;i=i+1) c=update(c,req[i]);
            req[n]=c[7:0] ^ corrupt; req[n+1]=c[15:8];
            for (i=0;i<5;i=i+1) reply[i]=req[i];
            reply[1]="Y";
            if (!query) for (i=0;i<128;i=i+1) begin
                for (k=0;k<4;k=k+1) reply[5+i*6+k]=req[38+i*4+k];
                reply[9+i*6]={req[550+i/8][i%8],i[6:0]};
                reply[10+i*6]=req[5];
            end
            c='1;
            for (i=0;i<m;i=i+1) c=update(c,reply[i]);
            reply[m]=c[7:0]; reply[m+1]=c[15:8];
            fork
                send(n+2);
                if (!corrupt) begin
                    #((n+1)*10*BIT_NS+9*BIT_NS);
                    allow_tx=1; allow_core=!query;
                    check_reply(m+2);
                    #(BIT_NS/2); allow_tx=0; allow_core=0;
                end
            join
            #(12*BIT_NS);
            if (calls != ((query || corrupt) ? 0 : 128)) $fatal(1,"calls %0d",calls);
        end
    endtask
    initial begin
        #200; reset_n=1; #6000;
        frame(1,1,16'h3812);
        frame(1,0,16'hab04);
        frame(0,1,16'h0708);
        frame(0,0,16'h1234);
        frame(1,0,16'h00ff);
        frame(0,0,16'hface);
        $display("PASS: 1M 8N1, bad CRC silence, nonce, two 128-result frames");
        $finish;
    end
    initial #40000000 $fatal(1,"timeout");
endmodule
